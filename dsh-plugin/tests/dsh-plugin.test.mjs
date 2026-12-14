import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { apply } from '../src/index.mjs';

test('win-ai-gateway DSH host plugin proxies /status, /unload, and registers /gw commands', async () => {
  const stub = http.createServer((req, res) => {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    if (req.url === '/sys/health') {
      res.end(JSON.stringify({ ok: true, power_mode: 'ac', ram_free_gb: 14.2, ram_total_gb: 32, tiers: { L0: { loaded: true, active_device: 'NPU' } } }));
    } else if (req.url === '/sys/telemetry') {
      res.end(JSON.stringify({ uptime_seconds: 12, total_requests: 3 }));
    } else if (req.url === '/sys/unload') {
      res.end(JSON.stringify({ ok: true, l1_unloaded: true, embed_unloaded: false, ram_free_gb: 18.0 }));
    } else {
      res.end('{}');
    }
  });
  await new Promise((r) => stub.listen(0, '127.0.0.1', r));
  const port = stub.address().port;
  const prev = process.env.WIN_AI_GATEWAY_URL;
  process.env.WIN_AI_GATEWAY_URL = `http://127.0.0.1:${port}`;
  try {
    let route;
    const cmds = new Map();
    const ctx = {
      webServer: { register: (r) => { route = r; return () => {}; } },
      effect: (fn) => fn(),
      inject: (_deps, fn) => fn({
        commands: { register: (c) => { cmds.set(c.name, c); return () => {}; } },
        effect: (f) => f(),
      }),
    };
    await apply(ctx);
    assert.equal(cmds.has('gw'), true);
    assert.equal(cmds.has('gw-unload'), true);

    const gwOut = await cmds.get('gw').handler();
    assert.equal(gwOut.kind, 'success');
    assert.ok(gwOut.text.includes('ACTIVE (NPU)'));

    const unOut = await cmds.get('gw-unload').handler();
    assert.equal(unOut.kind, 'success');
    assert.ok(unOut.text.includes('L1=true'));

    let status, body;
    await route.handler(
      { method: 'GET', url: '/win-ai-gateway-api/status' },
      { writeHead: (c) => { status = c; }, end: (b) => { body = JSON.parse(b); } },
    );
    assert.equal(status, 200);
    assert.equal(body.ok, true);
    assert.equal(body.telemetry.total_requests, 3);
  } finally {
    if (prev === undefined) delete process.env.WIN_AI_GATEWAY_URL;
    else process.env.WIN_AI_GATEWAY_URL = prev;
    stub.close();
  }
});
