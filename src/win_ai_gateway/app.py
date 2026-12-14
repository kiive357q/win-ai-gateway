"""FastAPI application factory for win-ai-gateway."""

from __future__ import annotations

import asyncio
import json
import os
import queue
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

import httpx
import psutil
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse

from .config import load_config
from .dashboard import DASHBOARD_HTML
from .router import resolve_tier as route_resolve_tier
from .router import should_escalate_npu
from .security_guard import check_text as guard_check
from .slots import EmbeddingSlot, LocalSlot, available_ov_devices, format_prompt, make_gen_config
from .telemetry import TelemetryStore, read_security_events


class GatewayState:
    def __init__(self, cfg: dict[str, Any], *, logger: Callable[[str], None] = print, probe_devices: bool = True) -> None:
        self.cfg = cfg
        self.log = logger
        self.telemetry = TelemetryStore()
        self.audit_log_path = Path(cfg.get("audit_log_path", "./.cache/security_guard.jsonl"))

        l0_cfg = cfg.get("l0_npu", {})
        l1_cfg = cfg.get("l1_igpu", {})
        self.ov_devices = available_ov_devices() if probe_devices else []

        npu_cw_dir = str(l0_cfg.get("npu_cw_model_dir", ""))
        use_npu_cw = bool(npu_cw_dir and Path(npu_cw_dir, "openvino_model.xml").exists() and "NPU" in self.ov_devices)
        l0_dir = npu_cw_dir if use_npu_cw else l0_cfg.get("model_dir_npu", "")
        l0_dev = "NPU" if use_npu_cw else l0_cfg.get("preferred_device", "GPU")
        l0_cache = l0_cfg.get("npu_cache_dir", "") if use_npu_cw else l0_cfg.get("cache_dir", "")

        self.l0 = LocalSlot(
            "L0",
            l0_dir,
            l0_dev,
            cache_dir=l0_cache,
            fallback_dir=l0_cfg.get("model_dir_fallback_gpu", ""),
            fallback_device=l0_cfg.get("fallback_device", "GPU"),
            npu_max_prompt_len=int(l0_cfg.get("npu_max_prompt_len", 1024)),
            npu_min_response_len=int(l0_cfg.get("npu_min_response_len", 384)),
            npu_generate_hint=str(l0_cfg.get("npu_generate_hint", "BEST_PERF")),
            logger=logger,
        )
        self.l1 = LocalSlot("L1", l1_cfg.get("model_dir", ""), l1_cfg.get("device", "GPU"), fallback_device="CPU", logger=logger)
        emb_cfg = cfg.get("embedding", {})
        self.embed = EmbeddingSlot(
            emb_cfg.get("model_dir", ""),
            emb_cfg.get("device", "CPU"),
            cache_dir=emb_cfg.get("cache_dir", ""),
            ttl_seconds=int(emb_cfg.get("ttl_seconds", 120)),
            query_instruction=str(emb_cfg.get("query_instruction", "")),
            logger=logger,
        )
        self.l0_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wg-l0")
        self.l1_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wg-l1")
        self.embed_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wg-embed")

        self.llama_swap_url = str(l1_cfg.get("llama_swap_url", "http://127.0.0.1:4010")).rstrip("/")
        self.llama_swap_models: list[str] = []
        self.remote_online: dict[str, Any] | None = None
        self.remote_models: list[str] = []

        self.power_mode = "ac"
        self.battery_percent: float | None = None
        self.free_ram_gb = 0.0
        self.total_ram_gb = round(psutil.virtual_memory().total / (1024**3), 2)
        self.governor_events: list[str] = []

    def update_system_metrics(self) -> None:
        vm = psutil.virtual_memory()
        self.free_ram_gb = round(vm.available / (1024**3), 2)
        bat = psutil.sensors_battery()
        if bat is None:
            self.power_mode = "ac"
            self.battery_percent = None
        else:
            self.power_mode = "ac" if bat.power_plugged else "battery"
            self.battery_percent = round(float(bat.percent), 1)

    def current_l1_ttl(self) -> int:
        l1_cfg = self.cfg.get("l1_igpu", {})
        return int(l1_cfg.get("ttl_battery_seconds", 60) if self.power_mode == "battery" else l1_cfg.get("ttl_ac_seconds", 180))

    def min_free_ram_gb(self) -> float:
        return float(self.cfg.get("l1_igpu", {}).get("min_free_ram_gb", 6.0))

    def record_event(self, text: str) -> None:
        self.governor_events.append(f"[{time.strftime('%H:%M:%S')}] {text}")
        self.governor_events = self.governor_events[-30:]

    def close(self) -> None:
        self.l1.unload("shutdown")
        self.embed.unload("shutdown")
        self.l0_executor.shutdown(wait=False)
        self.l1_executor.shutdown(wait=False)
        self.embed_executor.shutdown(wait=False)


def run_slot_sync(slot: LocalSlot, body: dict[str, Any], stop_strings: set[str], stop_ids: set[int]) -> str:
    with slot.infer_lock:
        pipe = slot.ensure_loaded()
        prompt = format_prompt(pipe, body.get("messages", []))
        gen_cfg = make_gen_config(pipe, body, stop_strings, stop_ids)
        result = pipe.generate(prompt, gen_cfg)
        slot.last_used = time.time()
        return str(result)


def create_app(
    cfg: dict[str, Any] | None = None,
    state: GatewayState | None = None,
    *,
    enable_background_tasks: bool = True,
) -> FastAPI:
    active_cfg = cfg if cfg is not None else load_config()
    active_state = state if state is not None else GatewayState(active_cfg)

    async def probe_backends_loop(stop_event: asyncio.Event) -> None:
        l2_cfg = active_cfg.get("l2_remote", {})
        interval = max(5, int(l2_cfg.get("probe_interval_seconds", 15)))
        timeout = float(l2_cfg.get("probe_timeout_seconds", 1.2))
        endpoints = l2_cfg.get("endpoints", [])

        async with httpx.AsyncClient(timeout=timeout) as client:
            while not stop_event.is_set():
                try:
                    r = await client.get(f"{active_state.llama_swap_url}/v1/models")
                    active_state.llama_swap_models = [str(m["id"]) for m in r.json().get("data", []) if m.get("id")] if r.status_code == 200 else []
                except Exception:
                    active_state.llama_swap_models = []

                found, found_models = None, []
                for ep in endpoints:
                    try:
                        r = await client.get(ep["models_url"])
                        if r.status_code == 200:
                            found = ep
                            found_models = [str(m["id"]) for m in r.json().get("data", []) if m.get("id")]
                            break
                    except Exception:
                        continue
                prev = active_state.remote_online["name"] if active_state.remote_online else None
                nxt = found["name"] if found else None
                if prev != nxt:
                    active_state.record_event(f"Remote GPU node changed: {prev} -> {nxt}")
                active_state.remote_online = found
                active_state.remote_models = found_models
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=interval)
                except asyncio.TimeoutError:
                    pass

    async def governor_loop(stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            active_state.update_system_metrics()
            if active_state.l1.is_loaded():
                idle_sec = time.time() - active_state.l1.last_used
                ttl = active_state.current_l1_ttl()
                if active_state.free_ram_gb < active_state.min_free_ram_gb():
                    if active_state.l1.unload(reason=f"low_ram:{active_state.free_ram_gb}GB"):
                        active_state.record_event(f"Auto-unloaded L1 (low free RAM: {active_state.free_ram_gb} GB)")
                elif idle_sec >= ttl:
                    if active_state.l1.unload(reason=f"idle_{int(idle_sec)}s"):
                        active_state.record_event(f"Auto-unloaded L1 after {int(idle_sec)}s idle ({active_state.power_mode} TTL={ttl}s)")
            if active_state.embed.is_loaded():
                emb_idle = time.time() - active_state.embed.last_used
                if active_state.free_ram_gb < active_state.min_free_ram_gb() or emb_idle >= active_state.embed.ttl_seconds:
                    if active_state.embed.unload(reason=f"idle_{int(emb_idle)}s"):
                        active_state.record_event(f"Auto-unloaded Embedding after {int(emb_idle)}s idle")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=10)
            except asyncio.TimeoutError:
                pass

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        active_state.update_system_metrics()
        stop_event = asyncio.Event()
        tasks: list[asyncio.Task[Any]] = []
        if enable_background_tasks:
            tasks.append(asyncio.create_task(probe_backends_loop(stop_event)))
            tasks.append(asyncio.create_task(governor_loop(stop_event)))
            if active_cfg.get("l0_npu", {}).get("preload", False):
                asyncio.get_running_loop().run_in_executor(active_state.l0_executor, active_state.l0.ensure_loaded)
        try:
            yield
        finally:
            stop_event.set()
            for t in tasks:
                t.cancel()
            active_state.close()

    app = FastAPI(title="win-ai-gateway", version="0.2.0", lifespan=lifespan)

    async def proxy_openai_chat(base_url: str, tier: str, model: str, body: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
        payload = dict(body)
        payload["model"] = model
        url = f"{base_url.rstrip('/')}/chat/completions"
        t0 = time.perf_counter()
        if payload.get("stream"):
            async def gen():
                async with httpx.AsyncClient(timeout=300.0, headers=headers) as client:
                    async with client.stream("POST", url, json=payload) as resp:
                        async for chunk in resp.aiter_bytes():
                            yield chunk
                active_state.telemetry.record(endpoint="/v1/chat/completions", tier=tier, model=model, device=tier, latency_ms=(time.perf_counter() - t0) * 1000, ok=True, stream=True)
            return StreamingResponse(gen(), media_type="text/event-stream")
        async with httpx.AsyncClient(timeout=300.0, headers=headers) as client:
            resp = await client.post(url, json=payload)
            active_state.telemetry.record(endpoint="/v1/chat/completions", tier=tier, model=model, device=tier, latency_ms=(time.perf_counter() - t0) * 1000, ok=resp.status_code == 200)
            return JSONResponse(status_code=resp.status_code, content=resp.json())

    async def stream_slot_sse(slot: LocalSlot, tier: str, model_name: str, body: dict[str, Any], stop_strings: set[str], stop_ids: set[int], executor: ThreadPoolExecutor):
        q: queue.Queue[str | None] = queue.Queue()
        req_id = f"chatcmpl-{int(time.time() * 1000)}"
        created = int(time.time())
        t0 = time.perf_counter()
        out_chars = 0

        def worker() -> None:
            try:
                with slot.infer_lock:
                    pipe = slot.ensure_loaded()
                    prompt = format_prompt(pipe, body.get("messages", []))
                    gen_cfg = make_gen_config(pipe, body, stop_strings, stop_ids)
                    pipe.generate(prompt, gen_cfg, lambda tok: (q.put(tok), False)[1])
                    slot.last_used = time.time()
            except Exception as exc:
                q.put(f"\n[Local AI Error: {exc}]")
            finally:
                q.put(None)

        loop = asyncio.get_running_loop()
        loop.run_in_executor(executor, worker)
        while True:
            try:
                token = await loop.run_in_executor(None, lambda: q.get(timeout=5.0))
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if token is None:
                break
            out_chars += len(token)
            chunk = {"id": req_id, "object": "chat.completion.chunk", "created": created, "model": model_name, "choices": [{"index": 0, "delta": {"content": token}, "finish_reason": None}]}
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        active_state.telemetry.record(endpoint="/v1/chat/completions", tier=tier, model=model_name, device=slot.active_device, latency_ms=(time.perf_counter() - t0) * 1000, ok=True, stream=True, chars_out=out_chars)
        yield f"data: {json.dumps({'id': req_id, 'object': 'chat.completion.chunk', 'created': created, 'model': model_name, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]})}\n\n"
        yield "data: [DONE]\n\n"

    @app.get("/", response_class=HTMLResponse)
    @app.get("/dashboard", response_class=HTMLResponse)
    async def dashboard() -> HTMLResponse:
        return HTMLResponse(DASHBOARD_HTML)

    @app.get("/sys/health")
    async def sys_health() -> dict[str, Any]:
        active_state.update_system_metrics()
        return {
            "ok": True,
            "version": "0.2.0",
            "ov_devices": active_state.ov_devices,
            "power_mode": active_state.power_mode,
            "battery_percent": active_state.battery_percent,
            "ram_free_gb": active_state.free_ram_gb,
            "ram_total_gb": active_state.total_ram_gb,
            "l1_ttl_seconds": active_state.current_l1_ttl(),
            "tiers": {
                "L0": {"loaded": active_state.l0.is_loaded(), "preferred_device": active_state.l0.preferred_device, "active_device": active_state.l0.active_device, "load_seconds": active_state.l0.load_seconds},
                "L1_OV": {"loaded": active_state.l1.is_loaded(), "active_device": active_state.l1.active_device, "load_seconds": active_state.l1.load_seconds, "unload_count": active_state.l1.unload_count, "idle_seconds": round(time.time() - active_state.l1.last_used, 1) if active_state.l1.is_loaded() else None},
                "L1_SWAP": {"url": active_state.llama_swap_url, "online": len(active_state.llama_swap_models) > 0, "models": active_state.llama_swap_models},
                "L2_REMOTE": {"online": active_state.remote_online is not None, "active_node": active_state.remote_online["name"] if active_state.remote_online else None, "models": active_state.remote_models},
                "EMBED": {"loaded": active_state.embed.is_loaded(), "device": active_state.embed.device, "unload_count": active_state.embed.unload_count, "ttl_seconds": active_state.embed.ttl_seconds},
            },
            "governor_events": active_state.governor_events[-10:],
        }

    @app.get("/sys/telemetry")
    async def sys_telemetry() -> dict[str, Any]:
        return active_state.telemetry.snapshot()

    @app.get("/sys/metrics", response_class=PlainTextResponse)
    async def sys_metrics() -> PlainTextResponse:
        active_state.update_system_metrics()
        return PlainTextResponse(
            active_state.telemetry.prometheus_text(
                ram_free_gb=active_state.free_ram_gb,
                ram_total_gb=active_state.total_ram_gb,
                l0_loaded=active_state.l0.is_loaded(),
                l1_loaded=active_state.l1.is_loaded(),
                embed_loaded=active_state.embed.is_loaded(),
            ),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @app.get("/sys/security-log")
    async def sys_security_log(limit: int = 20) -> dict[str, Any]:
        return {"ok": True, "events": read_security_events(active_state.audit_log_path, limit=max(1, min(100, limit)))}

    @app.post("/sys/unload")
    async def sys_unload() -> dict[str, Any]:
        return {
            "ok": True,
            "l1_unloaded": active_state.l1.unload("manual_api"),
            "embed_unloaded": active_state.embed.unload("manual_api"),
            "ram_free_gb": round(psutil.virtual_memory().available / (1024**3), 2),
        }

    @app.get("/v1/models")
    async def list_models() -> dict[str, Any]:
        now = int(time.time())
        items = [
            {"id": "local-npu", "object": "model", "created": now, "owned_by": "win-ai-gateway:L0"},
            {"id": "local-smart", "object": "model", "created": now, "owned_by": "win-ai-gateway:L1"},
            {"id": "remote-gpu", "object": "model", "created": now, "owned_by": "win-ai-gateway:L2"},
            {"id": "local-embed", "object": "model", "created": now, "owned_by": "win-ai-gateway:EMBED"},
        ]
        seen = {x["id"] for x in items}
        for m in active_state.llama_swap_models + active_state.remote_models:
            if m not in seen:
                items.append({"id": m, "object": "model", "created": now, "owned_by": "win-ai-gateway:dynamic"})
                seen.add(m)
        return {"object": "list", "data": items}

    @app.post("/v1/embeddings")
    async def create_embeddings(request: Request) -> Any:
        t0 = time.perf_counter()
        body = await request.json()
        raw_in = body.get("input", "")
        model_name = str(body.get("model") or "local-embed")
        input_type = str(body.get("input_type") or "").strip().lower()
        if isinstance(raw_in, str):
            texts, input_type = [raw_in], input_type or "query"
        elif isinstance(raw_in, list):
            texts, input_type = [str(x) for x in raw_in if str(x).strip()], input_type or "document"
        else:
            return JSONResponse(status_code=400, content={"error": {"message": "Invalid input"}})
        if not texts:
            return JSONResponse(status_code=400, content={"error": {"message": "Empty input"}})
        loop = asyncio.get_running_loop()
        vecs = await loop.run_in_executor(active_state.embed_executor, lambda: active_state.embed.embed(texts, input_type=input_type))
        active_state.telemetry.record(endpoint="/v1/embeddings", tier="EMBED", model=model_name, device=active_state.embed.device, latency_ms=(time.perf_counter() - t0) * 1000, ok=True, chars_out=len(vecs))
        return JSONResponse({"object": "list", "model": model_name, "data": [{"object": "embedding", "index": i, "embedding": v} for i, v in enumerate(vecs)], "usage": {"prompt_tokens": sum(len(t) for t in texts), "total_tokens": sum(len(t) for t in texts)}})

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> Any:
        t0 = time.perf_counter()
        body = await request.json()
        requested_model = str(body.get("model") or "local-npu")
        messages = body.get("messages", [])
        if body.get("guard", False):
            combined = "\n".join(str(m.get("content", "")) for m in messages)
            ok, reason = guard_check(combined, source="chat", action="completions", audit_path=active_state.audit_log_path)
            if not ok:
                return JSONResponse(status_code=403, content={"error": {"message": reason, "type": "security_guard_blocked"}})

        tier, resolved = route_resolve_tier(
            requested_model,
            cfg=active_cfg,
            remote_online=active_state.remote_online,
            remote_models=active_state.remote_models,
            llama_swap_models=active_state.llama_swap_models,
        )
        if tier == "L2" and active_state.remote_online:
            return await proxy_openai_chat(active_state.remote_online["base_url"], "L2", resolved, body)
        if tier == "L1_SWAP":
            return await proxy_openai_chat(f"{active_state.llama_swap_url}/v1", "L1_SWAP", resolved, body)
        if tier == "L3_UPSTREAM":
            up = active_cfg.get("l3_upstream", {})
            if not up.get("enabled") or not up.get("base_url"):
                return JSONResponse(status_code=503, content={"error": {"message": "L3 upstream not configured"}})
            api_key = os.environ.get(str(up.get("api_key_env", "")), "")
            hdrs = {"Authorization": f"Bearer {api_key}"} if api_key else None
            return await proxy_openai_chat(up["base_url"], "L3_UPSTREAM", resolved, body, headers=hdrs)

        if tier == "L0" and should_escalate_npu(messages, active_device=active_state.l0.active_device, npu_max_prompt_len=active_state.l0.npu_max_prompt_len):
            tier = "L1_OV"

        slot = active_state.l1 if tier == "L1_OV" else active_state.l0
        executor = active_state.l1_executor if tier == "L1_OV" else active_state.l0_executor
        stop_strings = {"<|eot_id|>", "<|end_of_text|>"} if tier == "L1_OV" else {"<|im_end|>", "<|endoftext|>"}
        stop_ids = {128001, 128008, 128009} if tier == "L1_OV" else {151643, 151645}

        if body.get("stream"):
            return StreamingResponse(stream_slot_sse(slot, tier, requested_model, body, stop_strings, stop_ids, executor), media_type="text/event-stream")

        loop = asyncio.get_running_loop()
        text = await loop.run_in_executor(executor, run_slot_sync, slot, body, stop_strings, stop_ids)
        active_state.telemetry.record(endpoint="/v1/chat/completions", tier=tier, model=requested_model, device=slot.active_device, latency_ms=(time.perf_counter() - t0) * 1000, ok=True, chars_out=len(text))
        return JSONResponse({
            "id": f"chatcmpl-{int(time.time() * 1000)}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": requested_model,
            "x_gateway_tier": tier,
            "x_active_device": slot.active_device,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        })

    @app.post("/v1/completions")
    async def text_completions(request: Request) -> Any:
        """OpenAI legacy /v1/completions compatibility route backed by the same 4-tier router."""
        t0 = time.perf_counter()
        body = await request.json()
        requested_model = str(body.get("model") or "local-npu")
        raw_prompt = body.get("prompt", "")
        prompt_text = "\n".join(str(x) for x in raw_prompt) if isinstance(raw_prompt, list) else str(raw_prompt)
        if not prompt_text.strip():
            return JSONResponse(status_code=400, content={"error": {"message": "Empty prompt"}})

        if body.get("guard", False):
            ok, reason = guard_check(prompt_text, source="completions", action="generate", audit_path=active_state.audit_log_path)
            if not ok:
                return JSONResponse(status_code=403, content={"error": {"message": reason, "type": "security_guard_blocked"}})

        messages = [{"role": "user", "content": prompt_text}]
        tier, resolved = route_resolve_tier(
            requested_model,
            cfg=active_cfg,
            remote_online=active_state.remote_online,
            remote_models=active_state.remote_models,
            llama_swap_models=active_state.llama_swap_models,
        )
        if tier == "L0" and should_escalate_npu(messages, active_device=active_state.l0.active_device, npu_max_prompt_len=active_state.l0.npu_max_prompt_len):
            tier = "L1_OV"

        if tier in ("L2", "L1_SWAP", "L3_UPSTREAM"):
            chat_body = {"model": resolved, "messages": messages, "max_tokens": body.get("max_tokens", 256), "temperature": body.get("temperature", 0.2)}
            if tier == "L2" and active_state.remote_online:
                prox = await proxy_openai_chat(active_state.remote_online["base_url"], "L2", resolved, chat_body)
            elif tier == "L1_SWAP":
                prox = await proxy_openai_chat(f"{active_state.llama_swap_url}/v1", "L1_SWAP", resolved, chat_body)
            else:
                up = active_cfg.get("l3_upstream", {})
                if not up.get("enabled") or not up.get("base_url"):
                    return JSONResponse(status_code=503, content={"error": {"message": "L3 upstream not configured"}})
                api_key = os.environ.get(str(up.get("api_key_env", "")), "")
                hdrs = {"Authorization": f"Bearer {api_key}"} if api_key else None
                prox = await proxy_openai_chat(up["base_url"], "L3_UPSTREAM", resolved, chat_body, headers=hdrs)
            if isinstance(prox, JSONResponse):
                data = json.loads(prox.body.decode("utf-8"))
                msg_text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                return JSONResponse(status_code=prox.status_code, content={
                    "id": f"cmpl-{int(time.time() * 1000)}",
                    "object": "text_completion",
                    "created": int(time.time()),
                    "model": requested_model,
                    "x_gateway_tier": tier,
                    "choices": [{"text": msg_text, "index": 0, "finish_reason": "stop"}],
                })
            return prox

        slot = active_state.l1 if tier == "L1_OV" else active_state.l0
        executor = active_state.l1_executor if tier == "L1_OV" else active_state.l0_executor
        stop_strings = {"<|eot_id|>", "<|end_of_text|>"} if tier == "L1_OV" else {"<|im_end|>", "<|endoftext|>"}
        stop_ids = {128001, 128008, 128009} if tier == "L1_OV" else {151643, 151645}
        loop = asyncio.get_running_loop()
        chat_payload = {"messages": messages, "max_tokens": body.get("max_tokens", 256), "temperature": body.get("temperature", 0.2)}
        text = await loop.run_in_executor(executor, run_slot_sync, slot, chat_payload, stop_strings, stop_ids)
        active_state.telemetry.record(endpoint="/v1/completions", tier=tier, model=requested_model, device=slot.active_device, latency_ms=(time.perf_counter() - t0) * 1000, ok=True, chars_out=len(text))
        return JSONResponse({
            "id": f"cmpl-{int(time.time() * 1000)}",
            "object": "text_completion",
            "created": int(time.time()),
            "model": requested_model,
            "x_gateway_tier": tier,
            "x_active_device": slot.active_device,
            "choices": [{"text": text, "index": 0, "finish_reason": "stop"}],
        })

    return app
