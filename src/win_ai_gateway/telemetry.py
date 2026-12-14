"""In-memory ring-buffer telemetry, latency percentiles, and Prometheus export."""

from __future__ import annotations

import json
import math
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((p / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


class TelemetryStore:
    def __init__(self, max_history: int = 200) -> None:
        self._lock = threading.Lock()
        self._started_at = time.time()
        self._history: deque[dict[str, Any]] = deque(maxlen=max_history)
        self._tier_counts: dict[str, int] = defaultdict(int)
        self._tier_errors: dict[str, int] = defaultdict(int)
        self._tier_latencies: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=200))
        self._total_requests = 0
        self._total_errors = 0
        self._total_chars_out = 0

    def record(
        self,
        *,
        endpoint: str,
        tier: str,
        model: str,
        device: str | None,
        latency_ms: float,
        ok: bool = True,
        stream: bool = False,
        chars_out: int = 0,
        error: str | None = None,
    ) -> None:
        entry = {
            "ts": time.strftime("%H:%M:%S"),
            "endpoint": endpoint,
            "tier": tier,
            "model": model,
            "device": device or "-",
            "latency_ms": round(float(latency_ms), 2),
            "ok": bool(ok),
            "stream": bool(stream),
            "chars_out": int(chars_out),
            "error": (error or "")[:160] if error else None,
        }
        with self._lock:
            self._total_requests += 1
            self._tier_counts[tier] += 1
            self._tier_latencies[tier].append(entry["latency_ms"])
            self._total_chars_out += max(0, int(chars_out))
            if not ok:
                self._total_errors += 1
                self._tier_errors[tier] += 1
            self._history.append(entry)

    def snapshot(self, recent_limit: int = 30) -> dict[str, Any]:
        with self._lock:
            tiers: dict[str, Any] = {}
            for tier, count in sorted(self._tier_counts.items()):
                lats = list(self._tier_latencies[tier])
                tiers[tier] = {
                    "requests": count,
                    "errors": self._tier_errors.get(tier, 0),
                    "avg_ms": round(sum(lats) / len(lats), 2) if lats else 0.0,
                    "p50_ms": percentile(lats, 50),
                    "p95_ms": percentile(lats, 95),
                }
            return {
                "uptime_seconds": round(time.time() - self._started_at, 1),
                "total_requests": self._total_requests,
                "total_errors": self._total_errors,
                "total_chars_out": self._total_chars_out,
                "by_tier": tiers,
                "recent": list(self._history)[-max(1, recent_limit):][::-1],
            }

    def prometheus_text(
        self,
        *,
        ram_free_gb: float = 0.0,
        ram_total_gb: float = 0.0,
        l0_loaded: bool = False,
        l1_loaded: bool = False,
        embed_loaded: bool = False,
    ) -> str:
        snap = self.snapshot(recent_limit=1)
        lines = [
            "# HELP win_ai_gateway_uptime_seconds Gateway uptime in seconds",
            "# TYPE win_ai_gateway_uptime_seconds gauge",
            f"win_ai_gateway_uptime_seconds {snap['uptime_seconds']}",
            f"win_ai_gateway_ram_free_gb {ram_free_gb}",
            f"win_ai_gateway_ram_total_gb {ram_total_gb}",
            f'win_ai_gateway_slot_loaded{{slot="L0"}} {1 if l0_loaded else 0}',
            f'win_ai_gateway_slot_loaded{{slot="L1"}} {1 if l1_loaded else 0}',
            f'win_ai_gateway_slot_loaded{{slot="EMBED"}} {1 if embed_loaded else 0}',
        ]
        for tier, stats in snap["by_tier"].items():
            safe = tier.replace('"', "")
            lines.append(f'win_ai_gateway_requests_total{{tier="{safe}"}} {stats["requests"]}')
            lines.append(f'win_ai_gateway_errors_total{{tier="{safe}"}} {stats["errors"]}')
            lines.append(f'win_ai_gateway_latency_p95_ms{{tier="{safe}"}} {stats["p95_ms"]}')
        return "\n".join(lines) + "\n"


def read_security_events(audit_path: Path, limit: int = 20) -> list[dict[str, Any]]:
    if not audit_path.exists():
        return []
    try:
        lines = audit_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for raw in lines[-max(1, limit):][::-1]:
        raw = raw.strip()
        if not raw:
            continue
        try:
            out.append(json.loads(raw))
        except Exception:
            continue
    return out
