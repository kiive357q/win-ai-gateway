"""Lazy-loaded OpenVINO GenAI LLM & Embedding slots with idle TTL & RAM auto-unload."""

from __future__ import annotations

import gc
import threading
import time
from pathlib import Path
from typing import Any, Callable


def _import_ov() -> tuple[Any, Any]:
    try:
        import openvino as ov
        import openvino_genai as ov_genai
        return ov, ov_genai
    except Exception:
        return None, None


def available_ov_devices() -> list[str]:
    ov, _ = _import_ov()
    if ov is None:
        return []
    try:
        return list(ov.Core().available_devices)
    except Exception:
        return []


class LocalSlot:
    """Thread-isolated OpenVINO GenAI pipeline slot with device fallback & unload support."""

    def __init__(
        self,
        slot_name: str,
        model_dir: str,
        device: str,
        *,
        cache_dir: str = "",
        fallback_dir: str = "",
        fallback_device: str = "GPU",
        npu_max_prompt_len: int = 1024,
        npu_min_response_len: int = 384,
        npu_generate_hint: str = "BEST_PERF",
        logger: Callable[[str], None] = lambda _m: None,
    ) -> None:
        self.slot_name = slot_name
        self.model_dir = model_dir
        self.preferred_device = device
        self.fallback_dir = fallback_dir
        self.fallback_device = fallback_device
        self.cache_dir = cache_dir
        self.npu_max_prompt_len = npu_max_prompt_len
        self.npu_min_response_len = npu_min_response_len
        self.npu_generate_hint = npu_generate_hint
        self._log = logger

        self.active_device: str | None = None
        self.active_model_dir: str | None = None
        self.pipe: Any = None
        self.lock = threading.Lock()
        self.infer_lock = threading.Lock()
        self.last_used = 0.0
        self.load_seconds = 0.0
        self.unload_count = 0
        self.last_error: str | None = None

    def is_loaded(self) -> bool:
        return self.pipe is not None

    def _build(self, model_dir: str, device: str) -> Any:
        _, ov_genai = _import_ov()
        if ov_genai is None:
            raise RuntimeError("Install optional dependency: pip install 'win-ai-gateway[openvino]'")
        kwargs: dict[str, Any] = {}
        dev_upper = device.upper()
        if dev_upper.startswith("GPU"):
            kwargs["GPU_ENABLE_LARGE_ALLOCATIONS"] = True
        elif dev_upper.startswith("NPU"):
            kwargs["MAX_PROMPT_LEN"] = self.npu_max_prompt_len
            kwargs["MIN_RESPONSE_LEN"] = self.npu_min_response_len
            if self.npu_generate_hint:
                kwargs["GENERATE_HINT"] = self.npu_generate_hint
        if self.cache_dir:
            Path(self.cache_dir).mkdir(parents=True, exist_ok=True)
            kwargs["CACHE_DIR"] = self.cache_dir
        return ov_genai.LLMPipeline(model_dir, device, **kwargs) if kwargs else ov_genai.LLMPipeline(model_dir, device)

    def ensure_loaded(self) -> Any:
        if self.pipe is not None:
            self.last_used = time.time()
            return self.pipe
        with self.lock:
            if self.pipe is not None:
                self.last_used = time.time()
                return self.pipe
            t0 = time.time()
            try:
                self._log(f"[{self.slot_name}] Loading {self.model_dir} on {self.preferred_device}")
                self.pipe = self._build(self.model_dir, self.preferred_device)
                self.active_device = self.preferred_device
                self.active_model_dir = self.model_dir
                self.load_seconds = round(time.time() - t0, 2)
                self.last_used = time.time()
                self.last_error = None
                return self.pipe
            except Exception as exc:
                self.last_error = f"{self.preferred_device}: {exc}"
                fb_dir = self.fallback_dir if (self.fallback_dir and Path(self.fallback_dir).exists()) else self.model_dir
                t1 = time.time()
                self.pipe = self._build(fb_dir, self.fallback_device)
                self.active_device = self.fallback_device
                self.active_model_dir = fb_dir
                self.load_seconds = round(time.time() - t1, 2)
                self.last_used = time.time()
                return self.pipe

    def unload(self, reason: str = "idle") -> bool:
        if self.pipe is None:
            return False
        if not self.infer_lock.acquire(blocking=False):
            return False
        try:
            with self.lock:
                if self.pipe is None:
                    return False
                self.pipe = None
                self.active_device = None
                self.unload_count += 1
                gc.collect()
                self._log(f"[{self.slot_name}] Unloaded (reason={reason})")
                return True
        finally:
            self.infer_lock.release()


class EmbeddingSlot:
    """Lazy on-demand OpenVINO TextEmbeddingPipeline (0 MB idle, auto-unload after TTL)."""

    def __init__(
        self,
        model_dir: str,
        device: str = "CPU",
        *,
        cache_dir: str = "",
        ttl_seconds: int = 120,
        query_instruction: str = "",
        logger: Callable[[str], None] = lambda _m: None,
    ) -> None:
        self.model_dir = model_dir
        self.device = device
        self.cache_dir = cache_dir
        self.ttl_seconds = max(30, int(ttl_seconds))
        self.query_instruction = query_instruction
        self._log = logger
        self.pipe: Any = None
        self.lock = threading.Lock()
        self.infer_lock = threading.Lock()
        self.last_used = 0.0
        self.load_seconds = 0.0
        self.unload_count = 0

    def is_loaded(self) -> bool:
        return self.pipe is not None

    def ensure_loaded(self) -> Any:
        if self.pipe is not None:
            self.last_used = time.time()
            return self.pipe
        with self.lock:
            if self.pipe is not None:
                self.last_used = time.time()
                return self.pipe
            _, ov_genai = _import_ov()
            if ov_genai is None:
                raise RuntimeError("Install optional dependency: pip install 'win-ai-gateway[openvino]'")
            if not Path(self.model_dir, "openvino_model.xml").exists():
                raise FileNotFoundError(f"Embedding model not found at {self.model_dir}")
            t0 = time.time()
            cfg = ov_genai.TextEmbeddingPipeline.Config()
            cfg.pooling_type = ov_genai.TextEmbeddingPipeline.PoolingType.LAST_TOKEN
            cfg.normalize = True
            if self.query_instruction:
                cfg.query_instruction = self.query_instruction
            kwargs: dict[str, Any] = {}
            if self.cache_dir:
                Path(self.cache_dir).mkdir(parents=True, exist_ok=True)
                kwargs["CACHE_DIR"] = self.cache_dir
            self.pipe = ov_genai.TextEmbeddingPipeline(self.model_dir, self.device, cfg, **kwargs)
            self.load_seconds = round(time.time() - t0, 2)
            self.last_used = time.time()
            return self.pipe

    def embed(self, texts: list[str], *, input_type: str = "document") -> list[list[float]]:
        with self.infer_lock:
            pipe = self.ensure_loaded()
            if input_type == "query":
                vecs = [list(map(float, pipe.embed_query(t))) for t in texts]
            else:
                vecs = [list(map(float, v)) for v in pipe.embed_documents(texts)]
            self.last_used = time.time()
            return vecs

    def unload(self, reason: str = "idle") -> bool:
        if self.pipe is None:
            return False
        if not self.infer_lock.acquire(blocking=False):
            return False
        try:
            with self.lock:
                if self.pipe is None:
                    return False
                self.pipe = None
                self.unload_count += 1
                gc.collect()
                self._log(f"[EMBED] Unloaded (reason={reason})")
                return True
        finally:
            self.infer_lock.release()


def format_prompt(pipe: Any, messages: list[dict[str, Any]]) -> str:
    clean_msgs: list[dict[str, str]] = []
    for m in messages:
        role = str(m.get("role", "user"))
        content = m.get("content", "")
        if isinstance(content, list):
            content = " ".join(str(c.get("text", "")) for c in content if isinstance(c, dict) and c.get("type") == "text")
        elif not isinstance(content, str):
            content = str(content)
        clean_msgs.append({"role": role, "content": content})
    try:
        return pipe.get_tokenizer().apply_chat_template(clean_msgs, add_generation_prompt=True)
    except Exception:
        parts = [f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in clean_msgs]
        parts.append("<|im_start|>assistant\n")
        return "".join(parts)


def make_gen_config(pipe: Any, body: dict[str, Any], stop_strings: set[str], stop_ids: set[int]) -> Any:
    cfg = pipe.get_generation_config()
    max_tokens = int(body.get("max_tokens") or body.get("max_completion_tokens") or 1024)
    cfg.max_new_tokens = max(16, min(4096, max_tokens))
    temp = body.get("temperature")
    if temp is not None and float(temp) <= 0.01:
        cfg.do_sample = False
    else:
        cfg.do_sample = True
        cfg.temperature = float(temp if temp is not None else 0.3)
        cfg.top_p = float(body.get("top_p", 0.9))
    user_stops = body.get("stop")
    all_stops = set(stop_strings)
    if isinstance(user_stops, str):
        all_stops.add(user_stops)
    elif isinstance(user_stops, list):
        all_stops.update(str(x) for x in user_stops if x)
    if all_stops:
        cfg.stop_strings = all_stops
    if stop_ids:
        try:
            cfg.eos_token_id = next(iter(stop_ids))
        except Exception:
            pass
    return cfg
