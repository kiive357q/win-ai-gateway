# win-ai-gateway · Windows 异构算力四级本地 AI 网关与 DSH 驾驶舱插件

[English](README.md) · [简体中文](README.zh-CN.md)

面向 Intel Core Ultra（NPU + Arc 核显 + 统一内存）Windows 笔记本打造的 OpenAI 兼容异构网关，解决「小模型常驻吃核显、大模型不卸载爆内存、离线台式机手动切地址」三大痛点，并附带预构建 **DeepSeek Harness (`0.2.2-rc.5+`)** 算力驾驶舱插件。

## 核心能力

1. **L0 极速常驻层（NPU）**：OpenVINO 对称 INT4 跑在 Intel AI Boost NPU，不占核显算力；遇到超长提示词自动升舱 L1 防止 NPU 静态长度溢出。
2. **L1 按需爆发层（iGPU / `llama-swap`）**：插电空闲 180s、电池空闲 60s 或可用内存低于 6GB 自动卸载归零内存。
3. **L2 局域网/Tailscale 独显卸载**：每 15 秒自动探活远端独显节点，离线自动降级回 L1。
4. **按需本地向量化（`/v1/embeddings`）**：支持 `Qwen3-Embedding-0.6B` OpenVINO CPU 懒加载，空闲 120s 自动卸载 0 常驻。
5. **嵌入式实时 Web 驾驶舱（`/`）与 Prometheus 指标（`/sys/metrics`）**：零前端依赖，实时展示电量、内存、分梯队 p50/p95 延迟与一键卸载。
6. **约 26µs 极简安全护栏**：拦截提权与中英文提示词注入（含不可见 Unicode 走私），常规放行零写盘。
7. **配套 DSH 插件（`dsh-plugin/`）**：右侧栏「AI Gateway」驾驶舱、28px 输入栏快捷按钮与零 Token 斜杠命令 `/gw`、`/gw-unload`。

## 快速开始

```powershell
pip install git+https://github.com/kiive357q/win-ai-gateway.git
win-ai-gateway init
win-ai-gateway serve --port 4000
```

## 开源协议

MIT © 2026 kiive357q
