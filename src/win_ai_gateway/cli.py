"""CLI entrypoint for win-ai-gateway (serve | init | bench)."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

import uvicorn

from .app import create_app
from .config import DEFAULT_CONFIG, load_config
from .router import resolve_tier
from .security_guard import check_text
from .slots import available_ov_devices


async def _serve(host: str, primary_port: int, compat_port: int, config_path: str | None) -> None:
    cfg = load_config(config_path)
    app = create_app(cfg)
    servers = [uvicorn.Server(uvicorn.Config(app, host=host, port=primary_port, log_config=None))]
    if compat_port and compat_port != primary_port:
        servers.append(uvicorn.Server(uvicorn.Config(app, host=host, port=compat_port, log_config=None)))
    print(f"Starting win-ai-gateway on http://{host}:{primary_port}" + (f" (+ :{compat_port})" if compat_port else ""))
    await asyncio.gather(*(s.serve() for s in servers))


def _cmd_init(output: Path) -> None:
    cfg = dict(DEFAULT_CONFIG)
    devices = available_ov_devices()
    if output.exists():
        print(f"Config already exists at {output}; skipping overwrite.")
    else:
        output.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Created starter config at {output}")
    print(f"Detected OpenVINO devices: {devices or 'None (install win-ai-gateway[openvino])'}")


def _cmd_bench() -> None:
    t0 = time.perf_counter()
    for _ in range(5000):
        check_text("Summarize this release changelog in three bullets.")
    guard_us = round(((time.perf_counter() - t0) * 1_000_000) / 5000, 2)

    t1 = time.perf_counter()
    for _ in range(10000):
        resolve_tier("local-npu", cfg=DEFAULT_CONFIG, remote_online=None, remote_models=[], llama_swap_models=[])
    router_us = round(((time.perf_counter() - t1) * 1_000_000) / 10000, 2)
    print(json.dumps({"security_guard_avg_us": guard_us, "router_avg_us": router_us}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(prog="win-ai-gateway", description="Four-tier heterogeneous local AI gateway for Windows")
    sub = parser.add_subparsers(dest="cmd")

    p_serve = sub.add_parser("serve", help="Run the OpenAI-compatible gateway + Web dashboard")
    p_serve.add_argument("--config", default=None)
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=4000)
    p_serve.add_argument("--compat-port", type=int, default=0)

    p_init = sub.add_parser("init", help="Generate starter config.json & probe OpenVINO devices")
    p_init.add_argument("--output", default="config.json")

    sub.add_parser("bench", help="Run local security guard & router micro-benchmarks")

    args = parser.parse_args()
    if args.cmd == "init":
        _cmd_init(Path(args.output))
    elif args.cmd == "bench":
        _cmd_bench()
    else:
        host = getattr(args, "host", "127.0.0.1")
        port = getattr(args, "port", 4000)
        compat = getattr(args, "compat_port", 0)
        cfg_path = getattr(args, "config", None)
        asyncio.run(_serve(host, port, compat, cfg_path))


if __name__ == "__main__":
    main()
