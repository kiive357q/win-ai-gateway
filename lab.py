"""Isolated streaming chat lab. See HANDOFF.md before using a live port."""
import argparse
import asyncio
import json
import math
import subprocess
import socket
import threading
import time

import uvicorn
from contextlib import contextmanager
from functools import partial
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import psutil

from win_ai_gateway import app

MODELS = ("local-npu", "local-smart", "remote-gpu")
CASES = (("Reply only with the result of 2+2.", "4"),
         ("Reply only with the uppercase form of cat.", "CAT"))


def answer(prompt):
    return next(value for question, value in CASES if question in prompt)


FIRST_DELAY = .04
TAIL_DELAY = .06


class Pipe:
    def __init__(self, paced=False):
        self.paced = paced

    def get_generation_config(self):
        return SimpleNamespace(max_new_tokens=16, do_sample=False)

    def generate(self, prompt, config, streamer):
        if self.paced:
            streamer("")
            time.sleep(FIRST_DELAY)
        for char in answer(prompt):
            streamer(char)
            if self.paced:
                time.sleep(TAIL_DELAY)


class Fragments(httpx.AsyncByteStream):
    def __init__(self, content):
        self.content = content

    async def __aiter__(self):
        yield b': ping\r\n\r\ndata:\r\n\r\ndata: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
        for char in self.content:
            data = json.dumps({"choices": [{"delta": {"content": char}}]}, ensure_ascii=False)
            packet = ("data: " + data + "\n\n").encode()
            cut = packet.rindex(char.encode()) + 1
            yield packet[:cut]
            await asyncio.sleep(FIRST_DELAY)
            yield packet[cut:]
            await asyncio.sleep(TAIL_DELAY)
        yield b"data: [DO"
        await asyncio.sleep(.005)
        yield b"NE]\n\n"


@contextmanager
def loopback(api, models):
    # Expose only the synthetic chat requests, never the management routes.
    from fastapi import Request
    from fastapi.responses import Response

    @api.middleware("http")
    async def restrict(request: Request, call_next):
        if request.method != "POST" or request.url.path != "/v1/chat/completions":
            return Response(status_code=404)
        body = await request.json()
        if not any(body == payload(model, q) for model in models for q, _ in CASES):
            return Response(status_code=403)
        return await call_next(request)

    config = uvicorn.Config(api, lifespan="off", log_config=None, access_log=False,
                            ws="none", timeout_graceful_shutdown=2)
    server = uvicorn.Server(config)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = perf_counter() + 5
            while not server.started:
                if not thread.is_alive() or perf_counter() > deadline:
                    raise RuntimeError("loopback server failed to start")
                time.sleep(.01)
            yield dict(base_url=f"http://127.0.0.1:{port}")
        finally:
            server.should_exit = True
            thread.join(5)
            if thread.is_alive():
                raise RuntimeError("loopback shutdown timed out")


def remote(request, paced=False):
    body = json.loads(request.content)
    assert request.url.host == "mock.invalid" and body["model"] == "lab-model"
    content = answer(body["messages"][0]["content"])
    if paced:
        return httpx.Response(200, stream=Fragments(content))
    chunk = json.dumps({"choices": [{"delta": {"content": content}}]})
    return httpx.Response(200, text=f"data: {chunk}\n\ndata: [DONE]\n\n")


@contextmanager
def gateway(port, paced=False):
    if port is not None:
        yield dict(base_url=f"http://127.0.0.1:{port}"), None
        return
    cfg = {"l3_upstream": {"enabled": False}}
    state = app.GatewayState(cfg, probe_devices=False, logger=lambda _: None)
    state.l0.pipe = Pipe(paced)
    state.l0.active_device = "NPU"
    state.l1.pipe = Pipe(paced)
    state.l1.active_device = "GPU"
    state.remote_online = {"base_url": "http://mock.invalid/v1"}
    state.remote_models = ["lab-model"]
    api = app.create_app(cfg, state, enable_background_tasks=False)
    handler = partial(remote, paced=True) if paced else remote
    factory = partial(httpx.AsyncClient, transport=httpx.MockTransport(handler), trust_env=False)
    try:
        with patch.object(app, "httpx", SimpleNamespace(AsyncClient=factory)):
            if paced:
                with loopback(api, MODELS) as options:
                    yield options, state
            else:
                yield dict(base_url="http://lab.invalid", transport=httpx.ASGITransport(app=api)), state
    finally:
        state.close()


def payload(model, question):
    return dict(model=model, messages=[dict(role="user", content=question)],
                stream=True, temperature=0, max_tokens=16)


async def stream(client, model, question, start, on_first=None):
    body = payload(model, question)
    first = None
    parts = []
    async with client.stream("POST", "/v1/chat/completions", json=body) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data:
                continue
            if data == "[DONE]":
                result = "".join(parts)
                if not result.strip() or "[Local AI Error:" in result:
                    raise ValueError("failed generation")
                return result, first
            event = json.loads(data)
            if "error" in event:
                raise ValueError("upstream error")
            if not event["choices"] and "usage" in event:
                continue
            content = event["choices"][0]["delta"].get("content")
            if content:
                if first is None:
                    first = (perf_counter() - start) * 1000
                    if on_first is not None:
                        on_first(first)
                parts.append(content)
    raise ValueError("incomplete SSE")


async def sample(client, model, case, deadline, buffered):
    question, expected = CASES[case]
    start = perf_counter()
    row = dict(case=case, error=None, correct=False, ttft_ms=None, chars=0)
    try:
        result, first = await asyncio.wait_for(stream(client, model, question, start), deadline)
        row.update(correct=result.strip() == expected, chars=len(result),
                   ttft_ms=None if buffered else first)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        row["error"] = "timeout"
    except httpx.HTTPStatusError as exc:
        row["error"] = f"http_{exc.response.status_code}"
    except (httpx.RequestError, ValueError, IndexError, TypeError, KeyError, AttributeError) as exc:
        row["error"] = type(exc).__name__
    row["elapsed_ms"] = (perf_counter() - start) * 1000
    return row


def summarize(rows, seconds):
    ok = [r for r in rows if not r["error"]]

    def stats(key):
        values = sorted(r[key] for r in ok if r[key] is not None)
        return {f"p{p}": values[math.ceil(len(values)*p/100)-1] if values else None
                for p in (50, 95)}

    return dict(success=len(ok), errors=len(rows)-len(ok),
                accuracy=sum(r["correct"] for r in ok)/len(rows),
                ttft_ms=stats("ttft_ms"), e2e_ms=stats("elapsed_ms"),
                requests_s=len(ok)/seconds, chars_s=sum(r["chars"] for r in ok)/seconds)


def board():
    try:
        output = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,power.draw,memory.used",
             "--format=csv,noheader,nounits"], timeout=3, text=True)
        return [dict(index=int(i), watts=float(w), memory_mib=float(m))
                for i, w, m in (line.split(",") for line in output.splitlines())]
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


async def run(args):
    paced = getattr(args, "synthetic_tcp", False)
    if paced and args.port is not None:
        raise ValueError("synthetic mode requires its own port")
    mode = "synthetic-gateway-tcp" if paced else ("live-unverified" if args.port else "mock-asgi")
    report = dict(schema=1, mode=mode,
                  fixture=CASES, concurrency=args.concurrency, timeout_s=args.timeout, groups=[])
    proc = psutil.Process()
    if paced:
        report["fixture_delays_s"] = dict(first=FIRST_DELAY, tail=TAIL_DELAY)
    with gateway(args.port, paced) as (options, state):
        async with httpx.AsyncClient(**options, trust_env=False, timeout=args.timeout) as client:
            for model in args.models:
                jobs = iter(range(len(CASES)*args.repeat))
                rows = []

                async def worker():
                    for i in jobs:
                        rows.append(await sample(client, model, i % len(CASES),
                                                 args.timeout, mode == "mock-asgi"))

                before = board() if args.nvidia else None
                rss = proc.memory_info().rss
                start = perf_counter()
                await asyncio.gather(*(worker() for _ in range(args.concurrency)))
                elapsed = perf_counter()-start
                report["groups"].append(dict(
                    requested=model, device=None, wall_s=elapsed, samples=rows,
                    summary=summarize(rows, elapsed), client_rss_bytes=[rss, proc.memory_info().rss],
                    host_nvidia=[before, board()] if args.nvidia else None))
            if state:
                report["mock_routes"] = state.telemetry.snapshot()["by_tier"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--synthetic-tcp", action="store_true")
    source.add_argument("--authorized-isolated-free-port", dest="port", type=int)
    parser.add_argument("--models", nargs="+", choices=MODELS, default=MODELS)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--nvidia", action="store_true")
    args = parser.parse_args()
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("invalid port")
    if not (1 <= args.repeat <= 10000 and 1 <= args.concurrency <= 64 and 0 < args.timeout <= 3600):
        parser.error("repeat 1..10000, concurrency 1..64, timeout (0,3600]")
    print(json.dumps(asyncio.run(run(args)), indent=2, allow_nan=False))
