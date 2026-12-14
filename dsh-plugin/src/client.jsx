import React, { useCallback, useEffect, useState, useSyncExternalStore } from 'react';
import { createPortal } from 'react-dom';

const PLUGIN_ID = 'dsh-win-ai-gateway';
const TAB_KIND = 'win-ai-gateway';
const LANG_KEY = 'dsh-win-ai-gateway:lang';
export const inject = ['slots'];

const I18N = {
  en: {
    title: 'Win-AI-Gateway',
    refresh: 'Refresh',
    unload: 'Unload L1',
    dashboard: 'Dashboard',
    offline: 'Gateway offline',
    offlineHint: 'to enable local NPU/iGPU tiers.',
    power: 'Power',
    freeRam: 'Free RAM',
    l1Ttl: 'L1 TTL',
    requests: 'Requests',
    uptime: 'Uptime',
  },
  zh: {
    title: '本地 AI 网关',
    refresh: '刷新',
    unload: '释放 L1',
    dashboard: '监控页',
    offline: '网关未运行',
    offlineHint: '以启用本地 NPU/核显/局域网算力分级。',
    power: '电源',
    freeRam: '可用内存',
    l1Ttl: 'L1 驻留',
    requests: '累计请求',
    uptime: '运行时长',
  },
};

function detectLang() {
  try {
    const saved = localStorage.getItem(LANG_KEY);
    if (saved === 'en' || saved === 'zh') return saved;
  } catch {}
  return typeof navigator !== 'undefined' && /^zh/i.test(navigator.language || '') ? 'zh' : 'en';
}

function makeStore() {
  let open = false;
  const ls = new Set();
  return {
    getSnapshot: () => open,
    subscribe: (fn) => { ls.add(fn); return () => ls.delete(fn); },
    toggle: () => { open = !open; ls.forEach((fn) => fn()); },
    close: () => { open = false; ls.forEach((fn) => fn()); },
  };
}

function BoltIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" />
    </svg>
  );
}

function GatewayPanel({ onClose }) {
  const [lang, setLang] = useState(detectLang);
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  const t = I18N[lang] || I18N.en;

  const toggleLang = () => {
    const next = lang === 'zh' ? 'en' : 'zh';
    setLang(next);
    try { localStorage.setItem(LANG_KEY, next); } catch {}
  };

  const load = useCallback(async () => {
    try {
      const r = await fetch('/win-ai-gateway-api/status');
      setData(await r.json());
    } catch (err) {
      setData({ ok: false, error: err.message });
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [load]);

  const unload = async () => {
    setBusy(true);
    setNotice('');
    try {
      const r = await fetch('/win-ai-gateway-api/unload', { method: 'POST' });
      const res = await r.json();
      setNotice(res.ok ? `Reclaimed RAM (Free: ${res.ram_free_gb} GB)` : `Unload error: ${res.error || r.status}`);
      await load();
    } catch (err) {
      setNotice(`Unload failed: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const h = data?.health;
  const ti = h?.tiers || {};
  const dashUrl = `${(data?.baseUrl || 'http://127.0.0.1:4000').replace(/\/+$/, '')}/dashboard`;
  return (
    <div className="wag-panel">
      <div className="wag-head">
        <strong>{t.title}</strong>
        <div className="wag-actions">
          <button type="button" onClick={toggleLang}>{lang === 'zh' ? 'EN' : '中文'}</button>
          <button type="button" onClick={load}>{t.refresh}</button>
          <button type="button" className="wag-danger" disabled={busy || !data?.ok} onClick={unload}>{t.unload}</button>
          {onClose && <button type="button" onClick={onClose}>×</button>}
        </div>
      </div>
      {!data?.ok ? (
        <p className="wag-muted">{t.offline} ({data?.baseUrl || '127.0.0.1:4000'}). Run <code>win-ai-gateway serve</code> {t.offlineHint}</p>
      ) : (
        <>
          <div className="wag-meta">
            <span>{t.power}: <b>{String(h.power_mode || 'ac').toUpperCase()}</b></span>
            <span>{t.freeRam}: <b>{h.ram_free_gb}/{h.ram_total_gb} GB</b></span>
            <span>{t.l1Ttl}: <b>{h.l1_ttl_seconds}s</b></span>
          </div>
          <div className="wag-grid">
            <div className="wag-card"><small>L0 NPU</small><b>{ti.L0?.loaded ? ti.L0.active_device : 'IDLE'}</b></div>
            <div className="wag-card"><small>L1 iGPU</small><b>{ti.L1_OV?.loaded ? ti.L1_OV.active_device : '0 MB'}</b></div>
            <div className="wag-card"><small>L2 LAN GPU</small><b>{ti.L2_REMOTE?.online ? ti.L2_REMOTE.active_node : 'OFFLINE'}</b></div>
            <div className="wag-card"><small>Embeddings</small><b>{ti.EMBED?.loaded ? ti.EMBED.device : '0 MB'}</b></div>
          </div>
          {data.telemetry && (
            <div className="wag-muted" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span>{t.requests}: {data.telemetry.total_requests} · {t.uptime}: {data.telemetry.uptime_seconds}s</span>
              <a href={dashUrl} target="_blank" rel="noreferrer" style={{ color: '#93c5fd' }}>{t.dashboard} ↗</a>
            </div>
          )}
        </>
      )}
      {notice && <div className="wag-notice">{notice}</div>}
    </div>
  );
}

function ModalHost({ store }) {
  const open = useSyncExternalStore(store.subscribe, store.getSnapshot, store.getSnapshot);
  if (!open) return null;
  return createPortal(
    <div className="wag-mask" onPointerDown={(e) => { if (e.target === e.currentTarget) store.close(); }}>
      <div className="wag-modal"><GatewayPanel onClose={store.close} /></div>
    </div>,
    document.body,
  );
}

function ToolbarBtn({ onOpen }) {
  return (
    <button type="button" className="wag-btn" title="Win-AI-Gateway Cockpit" aria-label="Win-AI-Gateway Cockpit" onClick={onOpen}>
      <BoltIcon />
    </button>
  );
}

export function apply(ctx) {
  const store = makeStore();
  ctx.effect(() => {
    const style = document.createElement('style');
    style.dataset.plugin = PLUGIN_ID;
    style.textContent = __WAG_CSS__;
    document.head.appendChild(style);
    return () => style.remove();
  }, 'win-ai-gateway: styles');

  ctx.effect(() => {
    const tabs = ctx.get('sidebarRightTabs');
    if (!tabs || typeof tabs.register !== 'function') return () => {};
    return tabs.register({
      id: PLUGIN_ID,
      kind: TAB_KIND,
      priority: 'extension',
      title: () => 'AI Gateway',
      guide: [{ id: 'win-ai-gateway', order: 12, title: () => 'AI Gateway', description: () => 'Local NPU/iGPU/LAN GPU telemetry & memory governor', icon: BoltIcon }],
    });
  }, 'win-ai-gateway: sidebar tab');

  ctx.effect(() => ctx.slots.inject('sidebar.right.pane.tab', () => ctx.slots.register(
    { name: 'sidebar.right.pane.tab', key: PLUGIN_ID },
    () => <GatewayPanel />,
  )), 'win-ai-gateway: sidebar tab body');

  ctx.effect(() => ctx.slots.inject('shell.overlay', () => ctx.slots.register(
    { name: 'shell.overlay', id: 'win-ai-gateway-modal', order: 35, inject: () => ({ store }) },
    ModalHost,
  )), 'win-ai-gateway: modal');

  ctx.effect(() => ctx.slots.inject('conversation.input.right', () => ctx.slots.register(
    { name: 'conversation.input.right', id: 'win-ai-gateway-trigger', order: 88, inject: () => ({ onOpen: store.toggle }) },
    ToolbarBtn,
  )), 'win-ai-gateway: trigger');
}
