window.__ModuleLoader__.load({id:"dsh-win-ai-gateway",factory:(require)=>{var module={exports:{}};var exports=module.exports;
var __create = Object.create;
var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __getProtoOf = Object.getPrototypeOf;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toESM = (mod, isNodeMode, target) => (target = mod != null ? __create(__getProtoOf(mod)) : {}, __copyProps(
  // If the importer is in node compatibility mode or this is not an ESM
  // file that has been converted to a CommonJS file using a Babel-
  // compatible transform (i.e. "__esModule" has not been set), then set
  // "default" to the CommonJS "module.exports" for node compatibility.
  isNodeMode || !mod || !mod.__esModule ? __defProp(target, "default", { value: mod, enumerable: true }) : target,
  mod
));
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

// src/client.jsx
var client_exports = {};
__export(client_exports, {
  apply: () => apply,
  inject: () => inject
});
module.exports = __toCommonJS(client_exports);
var import_react = __toESM(require("react"), 1);
var import_react_dom = require("react-dom");
var import_jsx_runtime = require("react/jsx-runtime");
var PLUGIN_ID = "dsh-win-ai-gateway";
var TAB_KIND = "win-ai-gateway";
var LANG_KEY = "dsh-win-ai-gateway:lang";
var inject = ["slots"];
var I18N = {
  en: {
    title: "Win-AI-Gateway",
    refresh: "Refresh",
    unload: "Unload L1",
    dashboard: "Dashboard",
    offline: "Gateway offline",
    offlineHint: "to enable local NPU/iGPU tiers.",
    power: "Power",
    freeRam: "Free RAM",
    l1Ttl: "L1 TTL",
    requests: "Requests",
    uptime: "Uptime"
  },
  zh: {
    title: "\u672C\u5730 AI \u7F51\u5173",
    refresh: "\u5237\u65B0",
    unload: "\u91CA\u653E L1",
    dashboard: "\u76D1\u63A7\u9875",
    offline: "\u7F51\u5173\u672A\u8FD0\u884C",
    offlineHint: "\u4EE5\u542F\u7528\u672C\u5730 NPU/\u6838\u663E/\u5C40\u57DF\u7F51\u7B97\u529B\u5206\u7EA7\u3002",
    power: "\u7535\u6E90",
    freeRam: "\u53EF\u7528\u5185\u5B58",
    l1Ttl: "L1 \u9A7B\u7559",
    requests: "\u7D2F\u8BA1\u8BF7\u6C42",
    uptime: "\u8FD0\u884C\u65F6\u957F"
  }
};
function detectLang() {
  try {
    const saved = localStorage.getItem(LANG_KEY);
    if (saved === "en" || saved === "zh") return saved;
  } catch {
  }
  return typeof navigator !== "undefined" && /^zh/i.test(navigator.language || "") ? "zh" : "en";
}
function makeStore() {
  let open = false;
  const ls = /* @__PURE__ */ new Set();
  return {
    getSnapshot: () => open,
    subscribe: (fn) => {
      ls.add(fn);
      return () => ls.delete(fn);
    },
    toggle: () => {
      open = !open;
      ls.forEach((fn) => fn());
    },
    close: () => {
      open = false;
      ls.forEach((fn) => fn());
    }
  };
}
function BoltIcon() {
  return /* @__PURE__ */ (0, import_jsx_runtime.jsx)("svg", { width: "16", height: "16", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "1.9", strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": "true", children: /* @__PURE__ */ (0, import_jsx_runtime.jsx)("polygon", { points: "13 2 3 14 12 14 11 22 21 10 12 10 13 2" }) });
}
function GatewayPanel({ onClose }) {
  const [lang, setLang] = (0, import_react.useState)(detectLang);
  const [data, setData] = (0, import_react.useState)(null);
  const [busy, setBusy] = (0, import_react.useState)(false);
  const [notice, setNotice] = (0, import_react.useState)("");
  const t = I18N[lang] || I18N.en;
  const toggleLang = () => {
    const next = lang === "zh" ? "en" : "zh";
    setLang(next);
    try {
      localStorage.setItem(LANG_KEY, next);
    } catch {
    }
  };
  const load = (0, import_react.useCallback)(async () => {
    try {
      const r = await fetch("/win-ai-gateway-api/status");
      setData(await r.json());
    } catch (err) {
      setData({ ok: false, error: err.message });
    }
  }, []);
  (0, import_react.useEffect)(() => {
    load();
    const timer = setInterval(load, 5e3);
    return () => clearInterval(timer);
  }, [load]);
  const unload = async () => {
    setBusy(true);
    setNotice("");
    try {
      const r = await fetch("/win-ai-gateway-api/unload", { method: "POST" });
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
  const dashUrl = `${(data?.baseUrl || "http://127.0.0.1:4000").replace(/\/+$/, "")}/dashboard`;
  return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-panel", children: [
    /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-head", children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("strong", { children: t.title }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-actions", children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", { type: "button", onClick: toggleLang, children: lang === "zh" ? "EN" : "\u4E2D\u6587" }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", { type: "button", onClick: load, children: t.refresh }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", { type: "button", className: "wag-danger", disabled: busy || !data?.ok, onClick: unload, children: t.unload }),
        onClose && /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", { type: "button", onClick: onClose, children: "\xD7" })
      ] })
    ] }),
    !data?.ok ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("p", { className: "wag-muted", children: [
      t.offline,
      " (",
      data?.baseUrl || "127.0.0.1:4000",
      "). Run ",
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("code", { children: "win-ai-gateway serve" }),
      " ",
      t.offlineHint
    ] }) : /* @__PURE__ */ (0, import_jsx_runtime.jsxs)(import_jsx_runtime.Fragment, { children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-meta", children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("span", { children: [
          t.power,
          ": ",
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("b", { children: String(h.power_mode || "ac").toUpperCase() })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("span", { children: [
          t.freeRam,
          ": ",
          /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("b", { children: [
            h.ram_free_gb,
            "/",
            h.ram_total_gb,
            " GB"
          ] })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("span", { children: [
          t.l1Ttl,
          ": ",
          /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("b", { children: [
            h.l1_ttl_seconds,
            "s"
          ] })
        ] })
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-grid", children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-card", children: [
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("small", { children: "L0 NPU" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("b", { children: ti.L0?.loaded ? ti.L0.active_device : "IDLE" })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-card", children: [
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("small", { children: "L1 iGPU" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("b", { children: ti.L1_OV?.loaded ? ti.L1_OV.active_device : "0 MB" })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-card", children: [
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("small", { children: "L2 LAN GPU" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("b", { children: ti.L2_REMOTE?.online ? ti.L2_REMOTE.active_node : "OFFLINE" })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-card", children: [
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("small", { children: "Embeddings" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("b", { children: ti.EMBED?.loaded ? ti.EMBED.device : "0 MB" })
        ] })
      ] }),
      data.telemetry && /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wag-muted", style: { display: "flex", justifyContent: "space-between", alignItems: "center" }, children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("span", { children: [
          t.requests,
          ": ",
          data.telemetry.total_requests,
          " \xB7 ",
          t.uptime,
          ": ",
          data.telemetry.uptime_seconds,
          "s"
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("a", { href: dashUrl, target: "_blank", rel: "noreferrer", style: { color: "#93c5fd" }, children: [
          t.dashboard,
          " \u2197"
        ] })
      ] })
    ] }),
    notice && /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "wag-notice", children: notice })
  ] });
}
function ModalHost({ store }) {
  const open = (0, import_react.useSyncExternalStore)(store.subscribe, store.getSnapshot, store.getSnapshot);
  if (!open) return null;
  return (0, import_react_dom.createPortal)(
    /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "wag-mask", onPointerDown: (e) => {
      if (e.target === e.currentTarget) store.close();
    }, children: /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "wag-modal", children: /* @__PURE__ */ (0, import_jsx_runtime.jsx)(GatewayPanel, { onClose: store.close }) }) }),
    document.body
  );
}
function ToolbarBtn({ onOpen }) {
  return /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", { type: "button", className: "wag-btn", title: "Win-AI-Gateway Cockpit", "aria-label": "Win-AI-Gateway Cockpit", onClick: onOpen, children: /* @__PURE__ */ (0, import_jsx_runtime.jsx)(BoltIcon, {}) });
}
function apply(ctx) {
  const store = makeStore();
  ctx.effect(() => {
    const style = document.createElement("style");
    style.dataset.plugin = PLUGIN_ID;
    style.textContent = ".wag-panel { padding:12px; color:#e5ecf7; font:12px/1.5 system-ui,-apple-system,sans-serif; }\n.wag-head { display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:10px; }\n.wag-actions { display:flex; gap:6px; }\n.wag-actions button { padding:4px 9px; border-radius:6px; border:1px solid #ffffff26; background:#1c2538; color:#e5ecf7; cursor:pointer; font-size:11px; }\n.wag-actions .wag-danger { border-color:#f8717166; color:#fecaca; background:#3b1820; }\n.wag-meta { display:flex; gap:10px; flex-wrap:wrap; margin-bottom:10px; color:#9eb0cf; }\n.wag-grid { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-bottom:10px; }\n.wag-card { padding:8px 10px; border-radius:8px; border:1px solid #ffffff1c; background:#131b2c; }\n.wag-card small { display:block; color:#93a6c8; font-size:10px; }\n.wag-card b { font-size:13px; color:#f1f5ff; }\n.wag-muted { color:#93a6c8; font-size:11px; margin:4px 0; }\n.wag-notice { margin-top:8px; padding:6px 8px; border-radius:6px; background:#1f3329; color:#86efac; font-size:11px; }\n.wag-mask { position:fixed; inset:0; z-index:9998; background:#00000070; display:grid; place-items:center; padding:16px; }\n.wag-modal { width:min(480px,100%); background:#0f1624; border:1px solid #2b3a59; border-radius:12px; box-shadow:0 16px 48px #000a; }\n.wag-btn { width:28px; height:28px; display:inline-grid; place-items:center; border:0; border-radius:6px; background:transparent; color:inherit; cursor:pointer; }\n.wag-btn:hover { background:#ffffff14; }\n";
    document.head.appendChild(style);
    return () => style.remove();
  }, "win-ai-gateway: styles");
  ctx.effect(() => {
    const tabs = ctx.get("sidebarRightTabs");
    if (!tabs || typeof tabs.register !== "function") return () => {
    };
    return tabs.register({
      id: PLUGIN_ID,
      kind: TAB_KIND,
      priority: "extension",
      title: () => "AI Gateway",
      guide: [{ id: "win-ai-gateway", order: 12, title: () => "AI Gateway", description: () => "Local NPU/iGPU/LAN GPU telemetry & memory governor", icon: BoltIcon }]
    });
  }, "win-ai-gateway: sidebar tab");
  ctx.effect(() => ctx.slots.inject("sidebar.right.pane.tab", () => ctx.slots.register(
    { name: "sidebar.right.pane.tab", key: PLUGIN_ID },
    () => /* @__PURE__ */ (0, import_jsx_runtime.jsx)(GatewayPanel, {})
  )), "win-ai-gateway: sidebar tab body");
  ctx.effect(() => ctx.slots.inject("shell.overlay", () => ctx.slots.register(
    { name: "shell.overlay", id: "win-ai-gateway-modal", order: 35, inject: () => ({ store }) },
    ModalHost
  )), "win-ai-gateway: modal");
  ctx.effect(() => ctx.slots.inject("conversation.input.right", () => ctx.slots.register(
    { name: "conversation.input.right", id: "win-ai-gateway-trigger", order: 88, inject: () => ({ onOpen: store.toggle }) },
    ToolbarBtn
  )), "win-ai-gateway: trigger");
}
return module.exports;}});
//# sourceMappingURL=client.js.map
