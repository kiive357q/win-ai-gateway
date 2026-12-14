"""Pure deterministic 4-tier heterogeneous routing & NPU prompt-length guard."""

from __future__ import annotations

from typing import Any


def resolve_tier(
    requested: str,
    *,
    cfg: dict[str, Any],
    remote_online: dict[str, Any] | None,
    remote_models: list[str],
    llama_swap_models: list[str],
) -> tuple[str, str]:
    req = (requested or "").strip()
    low = req.lower()

    if low in ("upstream", "cloud-upstream", "l3-upstream"):
        return ("L3_UPSTREAM", cfg.get("l3_upstream", {}).get("default_model") or req)

    l2_cfg = cfg.get("l2_remote", {})
    l2_id = str(l2_cfg.get("id", "remote-gpu")).lower()
    l2_aliases = {a.lower() for a in l2_cfg.get("aliases", [])}
    if low in (l2_id, *l2_aliases) or req in remote_models:
        if remote_online:
            target = req if req in remote_models else (remote_models[0] if remote_models else req)
            return ("L2", target)
        return ("L1_OV", cfg.get("l1_igpu", {}).get("id", "local-smart"))

    if req in llama_swap_models:
        return ("L1_SWAP", req)

    l1_cfg = cfg.get("l1_igpu", {})
    l1_id = str(l1_cfg.get("id", "local-smart")).lower()
    l1_aliases = {a.lower() for a in l1_cfg.get("aliases", [])}
    if low in (l1_id, *l1_aliases) or "llama" in low or "8b" in low or "30b" in low:
        return ("L1_OV", cfg.get("l1_igpu", {}).get("id", "local-smart"))

    return ("L0", cfg.get("l0_npu", {}).get("id", "local-npu"))


def estimate_message_chars(messages: list[dict[str, Any]]) -> int:
    total = 0
    for m in messages or []:
        content = m.get("content", "")
        if isinstance(content, list):
            total += sum(len(str(c.get("text", ""))) for c in content if isinstance(c, dict))
        else:
            total += len(str(content))
    return total


def should_escalate_npu(
    messages: list[dict[str, Any]],
    *,
    active_device: str | None,
    npu_max_prompt_len: int,
    char_multiplier: float = 1.6,
) -> bool:
    if (active_device or "").upper() != "NPU":
        return False
    char_guard = int(max(256, npu_max_prompt_len) * char_multiplier)
    return estimate_message_chars(messages) > char_guard
