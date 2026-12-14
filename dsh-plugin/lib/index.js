// src/index.mjs
var name = "win-ai-gateway-cockpit";
var inject = ["webServer"];
function gatewayBase() {
  return (process.env.WIN_AI_GATEWAY_URL || "http://127.0.0.1:4000").replace(/\/+$/, "");
}
function sendJson(res, status, data) {
  const body = JSON.stringify(data);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(body),
    "Cache-Control": "no-store"
  });
  res.end(body);
}
async function fetchGateway(path, opts = {}) {
  const r = await fetch(`${gatewayBase()}${path}`, {
    signal: AbortSignal.timeout(2500),
    ...opts
  });
  const data = await r.json();
  return { ok: r.ok, status: r.status, data };
}
async function apply(ctx) {
  ctx.effect(() => ctx.webServer.register({
    kind: "prefix",
    path: "/win-ai-gateway-api",
    handler: async (req, res) => {
      try {
        const sub = new URL(req.url, "http://127.0.0.1").pathname.slice("/win-ai-gateway-api".length) || "/";
        if (req.method === "GET" && sub === "/status") {
          const [health, telemetry] = await Promise.all([
            fetchGateway("/sys/health"),
            fetchGateway("/sys/telemetry").catch(() => ({ ok: false, data: null }))
          ]);
          sendJson(res, health.ok ? 200 : 502, { ok: health.ok, baseUrl: gatewayBase(), health: health.data, telemetry: telemetry.data });
          return;
        }
        if (req.method === "POST" && sub === "/unload") {
          const out = await fetchGateway("/sys/unload", { method: "POST" });
          sendJson(res, out.ok ? 200 : 502, out.data);
          return;
        }
        sendJson(res, 404, { ok: false, error: `Unknown endpoint: ${sub}` });
      } catch (error) {
        sendJson(res, 502, { ok: false, baseUrl: gatewayBase(), error: String(error?.message ?? error) });
      }
    }
  }), "win-ai-gateway: http api");
  ctx.inject(["commands"], (cmdCtx) => {
    const commands = cmdCtx.commands;
    if (!commands || typeof commands.register !== "function") return;
    cmdCtx.effect(() => commands.register({
      name: "gw",
      description: "Inspect Win-AI-Gateway local NPU/iGPU/LAN GPU/RAM/Power status (zero LLM tokens)",
      handler: async () => {
        try {
          const { ok, data } = await fetchGateway("/sys/health");
          if (!ok) return { kind: "error", text: `Gateway unreachable at ${gatewayBase()}` };
          const ti = data.tiers || {};
          const lines = [
            `Win-AI-Gateway (${gatewayBase()}) \xB7 Power: ${data.power_mode} \xB7 Free RAM: ${data.ram_free_gb}/${data.ram_total_gb} GB`,
            `\u2022 L0 NPU: ${ti.L0?.loaded ? `ACTIVE (${ti.L0.active_device})` : "IDLE"}`,
            `\u2022 L1 iGPU: ${ti.L1_OV?.loaded ? `ACTIVE (${ti.L1_OV.active_device}, idle ${ti.L1_OV.idle_seconds}s)` : "UNLOADED (0 MB)"}`,
            `\u2022 L2 LAN GPU: ${ti.L2_REMOTE?.online ? `ONLINE (${ti.L2_REMOTE.active_node})` : "OFFLINE"}`,
            `\u2022 Embedding: ${ti.EMBED?.loaded ? `ACTIVE (${ti.EMBED.device})` : "UNLOADED (0 MB)"}`
          ];
          return { kind: "success", text: lines.join("\n") };
        } catch (err) {
          return { kind: "error", text: `Win-AI-Gateway offline (${gatewayBase()}): ${err.message}` };
        }
      }
    }), "win-ai-gateway: /gw");
    cmdCtx.effect(() => commands.register({
      name: "gw-unload",
      description: "Unload L1 iGPU & Embedding models in Win-AI-Gateway to reclaim RAM immediately",
      handler: async () => {
        try {
          const { ok, data } = await fetchGateway("/sys/unload", { method: "POST" });
          if (!ok) return { kind: "error", text: "Failed to unload models." };
          return {
            kind: "success",
            text: `Unload done: L1=${data.l1_unloaded}, Embed=${data.embed_unloaded}. Free RAM: ${data.ram_free_gb} GB.`
          };
        } catch (err) {
          return { kind: "error", text: `Unload failed: ${err.message}` };
        }
      }
    }), "win-ai-gateway: /gw-unload");
  });
}
export {
  apply,
  inject,
  name
};
//# sourceMappingURL=index.js.map
