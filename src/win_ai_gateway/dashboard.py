"""Embedded zero-dependency live HTML5 Web Monitoring Dashboard & Chat Sandbox for win-ai-gateway v0.2.0."""

DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Win-AI-Gateway v0.2.0 · Heterogeneous Local AI Cockpit</title>
<style>
  :root { --bg:#0b101b; --card:#131b2c; --border:#24314d; --ink:#e8eefc; --muted:#8fa1c7; --ok:#34d399; --warn:#fbbf24; --bad:#f87171; --accent:#60a5fa; }
  * { box-sizing:border-box; }
  body { margin:0; font:14px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif; background:var(--bg); color:var(--ink); padding:20px; }
  header { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; margin-bottom:20px; }
  h1 { margin:0; font-size:20px; }
  .pill { display:inline-flex; align-items:center; gap:6px; padding:4px 10px; border-radius:999px; font-size:12px; border:1px solid var(--border); background:#111a2b; color:var(--muted); }
  .pill.ok { color:var(--ok); border-color:#34d39955; }
  .pill.warn { color:var(--warn); border-color:#fbbf2455; }
  .btn { background:#1d2d4a; color:var(--ink); border:1px solid #3b5998; border-radius:8px; padding:7px 14px; cursor:pointer; font-size:13px; }
  .btn.danger { border-color:#f8717166; color:#fecaca; background:#3b1820; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(230px,1fr)); gap:14px; margin-bottom:18px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px 16px; }
  .card h2 { margin:0 0 8px; font-size:12px; text-transform:uppercase; letter-spacing:.6px; color:var(--muted); display:flex; justify-content:space-between; align-items:center; }
  .big { font-size:22px; font-weight:600; margin:2px 0 6px; }
  .sub { font-size:12px; color:var(--muted); }
  .bar { height:8px; border-radius:99px; background:#1f2a42; overflow:hidden; margin:8px 0; }
  .bar > i { display:block; height:100%; background:linear-gradient(90deg,var(--accent),var(--ok)); }
  .cols { display:grid; grid-template-columns:1.2fr .8fr; gap:14px; margin-bottom:14px; }
  @media (max-width:900px) { .cols { grid-template-columns:1fr; } }
  table { width:100%; border-collapse:collapse; font-size:12px; }
  th,td { text-align:left; padding:7px 8px; border-bottom:1px solid #1e293b; }
  th { color:var(--muted); font-weight:500; }
  pre { background:#0a0f1a; border:1px solid var(--border); border-radius:8px; padding:10px; overflow:auto; max-height:220px; font-size:12px; white-space:pre-wrap; }
  select, textarea { background:#0a0f1a; color:var(--ink); border:1px solid var(--border); border-radius:8px; padding:7px 10px; font:inherit; }
  textarea { width:100%; resize:vertical; margin:8px 0; }
  .sandbox-row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
</style>
</head>
<body>
<header>
  <div>
    <h1>Win-AI-Gateway v0.2.0 · Heterogeneous AI Cockpit</h1>
    <div class="sub" id="meta">Connecting to local gateway...</div>
  </div>
  <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
    <span class="pill" id="powerPill">Power: -</span>
    <span class="pill" id="uptimePill">Uptime: -</span>
    <button class="btn danger" id="unloadBtn">Unload L1 / Embed</button>
    <button class="btn" id="refreshBtn">Refresh</button>
  </div>
</header>
<section class="grid" id="tierGrid"></section>
<section class="cols">
  <div class="card">
    <h2>Recent Requests <span id="reqSummary"></span></h2>
    <table>
      <thead><tr><th>Time</th><th>Tier</th><th>Model</th><th>Device</th><th>Latency(ms)</th><th>Status</th></tr></thead>
      <tbody id="reqRows"><tr><td colspan="6" class="sub">No requests yet</td></tr></tbody>
    </table>
  </div>
  <div class="card">
    <h2>Governor Events</h2>
    <pre id="govLog">Loading...</pre>
    <h2 style="margin-top:14px;">Security Guard Audit (~26us fast path)</h2>
    <pre id="secLog">No blocked events</pre>
  </div>
</section>
<section class="card" id="chatSandbox">
  <h2>Live Chat & Security Guard Sandbox <span class="sub" id="sandboxMeta"></span></h2>
  <div class="sandbox-row">
    <select id="sbModel">
      <option value="local-npu">local-npu (L0 NPU)</option>
      <option value="local-smart">local-smart (L1 iGPU)</option>
      <option value="remote-gpu">remote-gpu (L2 LAN GPU)</option>
    </select>
    <label class="sub" style="display:flex;align-items:center;gap:6px;">
      <input type="checkbox" id="sbGuard" checked /> Enable Security Guard (XPIA / PrivEsc check)
    </label>
    <button class="btn" id="sbSend">Send Prompt</button>
  </div>
  <textarea id="sbPrompt" rows="3" placeholder="Enter a prompt to test routing, latency, or XPIA guard blocking..."></textarea>
  <pre id="sbOut">Ready.</pre>
</section>
<script>
const $ = id => document.getElementById(id);
async function refresh() {
  const [h, t, s] = await Promise.all([
    fetch('/sys/health').then(r => r.json()),
    fetch('/sys/telemetry').then(r => r.json()),
    fetch('/sys/security-log').then(r => r.json()).catch(() => ({events:[]})),
  ]);
  const usedPct = h.ram_total_gb ? Math.round(((h.ram_total_gb - h.ram_free_gb) / h.ram_total_gb) * 100) : 0;
  $('meta').textContent = `OpenVINO Devices: ${(h.ov_devices||[]).join(', ') || 'None'} · RAM ${h.ram_free_gb}/${h.ram_total_gb} GB free (${usedPct}% used) · L1 TTL ${h.l1_ttl_seconds}s`;
  $('powerPill').textContent = `Power: ${h.power_mode.toUpperCase()}${h.battery_percent != null ? ' ' + h.battery_percent + '%' : ''}`;
  $('powerPill').className = 'pill ' + (h.power_mode === 'ac' ? 'ok' : 'warn');
  $('uptimePill').textContent = `Uptime: ${t.uptime_seconds}s · Reqs: ${t.total_requests}`;
  const ti = h.tiers || {};
  const cards = [
    { title:'L0 Always-On (NPU)', val: ti.L0?.loaded ? (ti.L0.active_device || 'ON') : 'Idle', ok: ti.L0?.loaded, sub: `Load ${ti.L0?.load_seconds ?? '-'}s · Preferred ${ti.L0?.preferred_device ?? '-'}` },
    { title:'L1 Burst (iGPU)', val: ti.L1_OV?.loaded ? (ti.L1_OV.active_device || 'ON') : 'Unloaded (0 MB)', ok: ti.L1_OV?.loaded, sub: `Unloads ${ti.L1_OV?.unload_count ?? 0} · Idle ${ti.L1_OV?.idle_seconds ?? '-'}s` },
    { title:'L1 Vulkan (llama-swap)', val: ti.L1_SWAP?.online ? `${ti.L1_SWAP.models.length} models` : 'Offline', ok: ti.L1_SWAP?.online, sub: (ti.L1_SWAP?.models || []).slice(0,3).join(', ') || ti.L1_SWAP?.url || '-' },
    { title:'L2 LAN GPU Offload', val: ti.L2_REMOTE?.online ? ti.L2_REMOTE.active_node : 'Offline (Failover L1)', ok: ti.L2_REMOTE?.online, sub: `${(ti.L2_REMOTE?.models || []).length} remote models` },
    { title:'On-Demand Embeddings', val: ti.EMBED?.loaded ? `Active (${ti.EMBED.device})` : 'Unloaded (0 MB)', ok: ti.EMBED?.loaded, sub: `TTL ${ti.EMBED?.ttl_seconds ?? 120}s · Unloads ${ti.EMBED?.unload_count ?? 0}` },
    { title:'Host Memory', val: `${h.ram_free_gb} GB Free`, ok: h.ram_free_gb >= 6, sub: `Total ${h.ram_total_gb} GB`, bar: usedPct },
  ];
  $('tierGrid').innerHTML = cards.map(c => `<div class="card"><h2>${c.title} <span class="pill ${c.ok?'ok':''}">${c.ok?'ACTIVE':'IDLE'}</span></h2><div class="big">${c.val}</div>${c.bar!=null?`<div class="bar"><i style="width:${c.bar}%"></i></div>`:''}<div class="sub">${c.sub}</div></div>`).join('');
  $('reqSummary').textContent = Object.entries(t.by_tier || {}).map(([k,v]) => `${k}:${v.requests} (p95 ${v.p95_ms}ms)`).join(' · ');
  $('reqRows').innerHTML = (t.recent || []).length ? t.recent.slice(0, 15).map(r => `<tr><td>${r.ts}</td><td>${r.tier}</td><td>${r.model}</td><td>${r.device}</td><td>${r.latency_ms}</td><td style="color:${r.ok?'var(--ok)':'var(--bad)'}">${r.ok?'OK':'ERR'}</td></tr>`).join('') : '<tr><td colspan="6" class="sub">No requests yet</td></tr>';
  $('govLog').textContent = (h.governor_events || []).length ? h.governor_events.join('\\n') : 'No governor events yet.';
  $('secLog').textContent = (s.events || []).length ? s.events.map(e => `[${e.ts}] ${e.category}/${e.rule}: ${e.sample}`).join('\\n') : 'No blocked events.';
}
$('sbSend').onclick = async () => {
  const prompt = $('sbPrompt').value.trim();
  if (!prompt) return;
  $('sbOut').textContent = 'Running...';
  const t0 = performance.now();
  try {
    const r = await fetch('/v1/chat/completions', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ model: $('sbModel').value, guard: $('sbGuard').checked, messages: [{role:'user', content: prompt}] }),
    });
    const j = await r.json();
    const dt = Math.round(performance.now() - t0);
    if (!r.ok) {
      $('sandboxMeta').textContent = `HTTP ${r.status} · ${dt}ms`;
      $('sbOut').textContent = JSON.stringify(j, null, 2);
    } else {
      $('sandboxMeta').textContent = `Tier: ${j.x_gateway_tier || '-'} · Device: ${j.x_active_device || '-'} · ${dt}ms`;
      $('sbOut').textContent = j.choices?.[0]?.message?.content || JSON.stringify(j, null, 2);
    }
    refresh();
  } catch (e) {
    $('sbOut').textContent = `Request failed: ${e.message}`;
  }
};
$('refreshBtn').onclick = refresh;
$('unloadBtn').onclick = async () => { await fetch('/sys/unload', {method:'POST'}); refresh(); };
refresh(); setInterval(refresh, 3000);
</script>
</body>
</html>
"""
