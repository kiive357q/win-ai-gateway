"""Portable configuration loader & default schema for win-ai-gateway."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    "host": "127.0.0.1",
    "ports": {"primary": 4000, "legacy_compat": 0},
    "models_dir": "./models",
    "gguf_models_dir": "./models/gguf",
    "audit_log_path": "./.cache/security_guard.jsonl",
    "l0_npu": {
        "id": "local-npu",
        "aliases": ["local-fast", "qwen2.5-1.5b", "qwen2.5-1.5b-int4", "auto-fast"],
        "npu_cw_model_dir": "./models/Qwen2.5-1.5B-Instruct-int4-sym-ov",
        "model_dir_npu": "./models/Qwen2.5-1.5B-Instruct-int4-sym-ov",
        "model_dir_fallback_gpu": "./models/qwen2.5-1.5b-int4",
        "cache_dir": "./.cache/ov_gpu_cache",
        "npu_cache_dir": "./.cache/ov_npu_cache",
        "npu_max_prompt_len": 1024,
        "npu_min_response_len": 384,
        "npu_generate_hint": "BEST_PERF",
        "preferred_device": "NPU",
        "fallback_device": "GPU",
        "preload": False,
    },
    "embedding": {
        "id": "local-embed",
        "aliases": ["qwen3-embedding-0.6b", "text-embedding-3-small", "local-embedding"],
        "model_dir": "./models/Qwen3-Embedding-0.6B-int4-cw-ov",
        "device": "CPU",
        "cache_dir": "./.cache/ov_embed_cache",
        "ttl_seconds": 120,
        "query_instruction": "Instruct: Given a query, retrieve relevant passages.\nQuery: ",
    },
    "l1_igpu": {
        "id": "local-smart",
        "aliases": ["llama-3.1-8b-instruct-ov-int4", "local-8b"],
        "model_dir": "./models/llama-3.1-8b-instruct-ov-int4",
        "device": "GPU",
        "llama_swap_url": "http://127.0.0.1:4010",
        "ttl_ac_seconds": 180,
        "ttl_battery_seconds": 60,
        "min_free_ram_gb": 6.0,
    },
    "l2_remote": {
        "id": "remote-gpu",
        "aliases": ["desktop-gpu", "auto-heavy", "lan-gpu"],
        "endpoints": [
            {
                "name": "lan-gpu-node",
                "base_url": "http://192.168.1.100:4000/v1",
                "models_url": "http://192.168.1.100:4000/v1/models",
            }
        ],
        "probe_interval_seconds": 15,
        "probe_timeout_seconds": 1.2,
    },
    "l3_upstream": {
        "enabled": False,
        "base_url": "",
        "api_key_env": "WIN_AI_GATEWAY_UPSTREAM_KEY",
        "default_model": "",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    path: Path | None = None
    if config_path is not None:
        path = Path(config_path)
    elif os.environ.get("WIN_AI_GATEWAY_CONFIG"):
        path = Path(os.environ["WIN_AI_GATEWAY_CONFIG"])
    elif Path("config.json").exists():
        path = Path("config.json")

    raw: dict[str, Any] = {}
    if path and path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
    return _deep_merge(DEFAULT_CONFIG, raw)
