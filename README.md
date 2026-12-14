# win-ai-gateway

[English](README.md) · [简体中文](README.zh-CN.md)

**Four-tier heterogeneous OpenAI-compatible AI gateway for Windows laptops (Intel Core Ultra NPU + Arc iGPU / Vulkan + LAN GPU Offload) + DeepSeek Harness Cockpit Plugin.**

Built for real-world 32 GB UMA laptops (Intel Core Ultra / Arc iGPU / Intel AI Boost NPU) where keeping an 8B+ model permanently loaded wastes gigabytes of unified memory and drains battery, while small always-on tasks deserve instant sub-second NPU responsiveness.

## Four-Tier Architecture

| Tier | Model Alias | Hardware Target | Memory Governance |
| :--- | :--- | :--- | :--- |
| **L0 Always-On** | `local-npu` | Intel AI Boost NPU (OpenVINO INT4-sym, `BEST_PERF`) | Always warm; prompts exceeding static `MAX_PROMPT_LEN` auto-escalate to L1 |
| **L1 On-Demand Burst** | `local-smart` / `llama-swap` models | Intel Arc iGPU (OpenVINO `GPU_ENABLE_LARGE_ALLOCATIONS=True`) or Vulkan `llama-swap` | **Auto-unloads to 0 MB** after AC TTL (180s), Battery TTL (60s), or free RAM `< 6 GB` |
| **L2 LAN GPU Offload** | `remote-gpu` | LAN / Tailscale desktop GPU (OpenAI / Ollama endpoint) | Probes every 15s; **instant failover to L1** when offline |
| **L3 Optional Upstream** | `upstream` | Optional cloud OpenAI-compatible upstream | Opt-in API key via env var |
| **On-Demand Embeddings** | `local-embed` | CPU OpenVINO `TextEmbeddingPipeline` (`LAST_TOKEN`, normalized) | Lazy loads on `/v1/embeddings`, auto-unloads after 120s idle |

## Built-in Features

- **Embedded Zero-Dependency Web Dashboard (`GET /`)**: Live tier cards, battery/AC status, RAM gauge, per-tier p50/p95 latency telemetry, governor events, security audit log, and one-click **Unload L1 / Embed**.
- **Prometheus Metrics (`GET /sys/metrics`)** & JSON telemetry (`GET /sys/telemetry`).
- **~26 µs Zero-Disk-IO Security Guard (`security_guard.py`)**: Blocks privilege escalation (`RunAs`, `HKLM` tampering, Defender/Firewall disabling, encoded remote exec) and EN/ZH prompt injection (XPIA + invisible Unicode smuggling); writes JSONL audit log only on block.
- **Prebuilt DeepSeek Harness Plugin (`dsh-plugin/`)**: Mounts `win-ai-gateway` models into DSH, adds a right-sidebar **AI Gateway** cockpit tab + 28px composer trigger, and zero-token slash commands `/gw` and `/gw-unload`.

## Quick Start

```powershell
pip install git+https://github.com/kiive357q/win-ai-gateway.git
# Optional OpenVINO acceleration on Intel Core Ultra:
pip install "win-ai-gateway[openvino]"

# Generate starter config.json & probe OpenVINO devices
win-ai-gateway init

# Start gateway + Web dashboard on http://127.0.0.1:4000
win-ai-gateway serve --port 4000 --compat-port 8000

# Run local router & security guard micro-benchmarks
win-ai-gateway bench
```

## DeepSeek Harness Plugin (`dsh-plugin/`)

Install the prebuilt `.tgz` from [GitHub Releases](https://github.com/kiive357q/win-ai-gateway/releases) or directly from `dsh-plugin/`:

```powershell
dsh plugin --profile desktop add ./dsh-plugin
```

Supports `engines.dsh: ">=0.2.2-rc.5 <0.3.0"`. Set `WIN_AI_GATEWAY_URL` if running on a custom port.

## License

MIT © 2026 kiive357q
