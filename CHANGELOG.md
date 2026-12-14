# Changelog

## v0.2.0 (2026-12-14)
- **OpenAI Legacy `/v1/completions` Compatibility**: Routes text-completion prompts through the same 4-tier NPU/iGPU/LAN GPU router, NPU auto-escalation, security guard, and Prometheus telemetry.
- **Built-in Live Chat & Security Guard Sandbox in Dashboard**: Test routing tier, active OpenVINO device, latency, and XPIA blocking directly inside `/dashboard`.
- **Portable Windows Setup Script (`scripts/Install-WinAiGateway.ps1`)**: Zero-admin `.venv` setup, `config.json` bootstrap, and optional current-user logon Scheduled Task registration.
- **`dsh-win-ai-gateway` v0.2.0 Plugin**: Added live EN / 简体中文 UI toggle and direct Dashboard deep-link inside the DSH sidebar cockpit.

## v0.1.0 (2026-12-14)
- Initial open-source release of `win-ai-gateway` + prebuilt `dsh-win-ai-gateway` DeepSeek Harness `0.2.2-rc.5+` plugin.
- Modular Python package (`config`, `router`, `slots`, `telemetry`, `security_guard`, `dashboard`, `app`, `cli`).
- Embedded live Web Dashboard (`/`), Prometheus metrics (`/sys/metrics`), JSON telemetry (`/sys/telemetry`), and ~26us security guard.
- Prebuilt DSH plugin with right-sidebar cockpit tab, 28px modal trigger, and `/gw` & `/gw-unload` slash commands.
