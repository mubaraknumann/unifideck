#!/usr/bin/env node
/**
 * Capture real Steam UI source for the frontend's resolver tests.
 *
 * Connects to a running Steam client's CEF debugger, reads the Vite module
 * scopes Decky Loader v4 publishes (window.DFLModules.moduleScopes), and
 * writes every value our lookups examine, plus the values those reference by
 * name (one hop), as data: name, chunk, kind, own source, arity, method and
 * static names, plain-object contents. The vitest in
 * src/lib/steam-bridge/steam-modules/fixtures.test.ts rebuilds fake scopes
 * from it and runs the real resolvers, so each target is pinned to Steam's
 * actual output for that build.
 *
 * Usage:
 *   node scripts/steam-fixtures/capture.mjs [--port 8080] [--host localhost]
 * Writes src/test-support/steam-fixtures/vite-<CLSTAMP>.json.gz
 */
import { writeFileSync, mkdirSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const args = process.argv.slice(2);
const opt = (name, dflt) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : dflt;
};
const HOST = opt("host", "localhost");
const PORT = opt("port", "8080");
const REPO = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const OUT_DIR = join(REPO, "src", "test-support", "steam-fixtures");

/**
 * Readable anchors our resolvers search by (see steam-modules/ and the
 * native-app-details, tile-badge, context-menu and Battle.net lookups).
 * Anything whose own source holds one is captured.
 */
const INTEREST = [
  "bShowStreamingSelector",
  "GamepadUI.App.Tab",
  "activeTab",
  "rightColumnSection",
  "icon_achieved",
  "sIconURL",
  "suppresstooltip",
  "#DeckVerified_CategoryLabel_Unknown",
  "#SteamOS_CategoryLabel_Unknown",
  "steam_deck_compat_category",
  "GetCollectionListForAppID",
  "QueueAppRequest",
  "Either rgSources or app must be specified",
  "GetCustomLogoImageURLs",
  "launchSource",
  "showing launch options",
  "bShowFriendsAsIcons",
  "BIsMusicAlbum",
  "RegisterForDownloadItemsUpdate",
  "gridcell",
  "refItemsPerRow",
  "m_mountedSmartScrollContainers",
];

const PAGE_JS = `(() => {
  const INTEREST = ${JSON.stringify(INTEREST)};
  const M = Symbol.for("react.memo"), F = Symbol.for("react.forward_ref");
  const scopes = window.DFLModules?.moduleScopes;
  if (!(scopes instanceof Map)) return { error: "no DFLModules.moduleScopes (Vite build + Decky v4 required)" };
  const protoSrc = (p) => { let s = ""; if (!p || p === Object.prototype || p === Function.prototype) return s;
    for (const n of Object.getOwnPropertyNames(p)) { if (n === "constructor") continue;
      try { const d = Object.getOwnPropertyDescriptor(p, n); if (typeof d.value === "function") s += String(d.value); if (d.get) s += String(d.get); } catch {} }
    return s; };
  const plain = (v) => { const p = Object.getPrototypeOf(v); return p === null || p === Object.prototype; };
  const own = (v) => { try {
    // Unifideck's own patches stash Steam's original on the owner; capture
    // Steam's code, not ours, when the plugin is running.
    if (v?.$$typeof === M) { const t = v.__unifideckOrig_type ?? v.__unifideckOrigType ?? v.type;
      return String(t) + (t?.$$typeof === F ? String(t.__unifideckOrig_render ?? t.render) : ""); }
    if (v?.$$typeof === F) return String(v.__unifideckOrig_render ?? v.render);
    if (typeof v === "function") return String(v) + protoSrc(v.prototype);
    if (v && typeof v === "object" && !Array.isArray(v) && !plain(v)) { const p = Object.getPrototypeOf(v); return String(p.constructor) + protoSrc(p); }
  } catch {} return ""; };
  const kind = (v) => v?.$$typeof === M ? "memo" : v?.$$typeof === F ? "fwd"
    : typeof v === "function" ? (v.prototype?.isReactComponent ? "class" : "fn")
    : v && typeof v === "object" ? (plain(v) ? "data" : "instance") : typeof v;
  const entry = (unit, name, v) => {
    const k = kind(v);
    const e = { unit, name, kind: k };
    if (k === "data") {
      const d = {}; let ok = true;
      for (const key of Object.keys(v)) { const x = v[key]; if (["string","number","boolean"].includes(typeof x)) d[key] = x; else ok = false; }
      e.data = d; e.complete = ok; return e;
    }
    if (k === "string" || k === "number") { e.value = v; return e; }
    e.source = own(v);
    if (k === "fn" || k === "class") {
      e.arity = v.length;
      e.statics = Object.getOwnPropertyNames(v).filter(n => { try { return typeof v[n] === "function"; } catch { return false; } });
    }
    if (k === "instance") e.methods = Object.getOwnPropertyNames(Object.getPrototypeOf(v)).filter(n => n !== "constructor");
    return e;
  };
  // Whole-identifier reference test, written without backslashes (this
  // code travels inside a template literal).
  const isId = (c) => c !== undefined && /[A-Za-z0-9_$]/.test(c);
  const refersTo = (s, name) => {
    for (let i = s.indexOf(name); i !== -1; i = s.indexOf(name, i + 1)) {
      const before = s[i - 1], after = s[i + name.length];
      if (!isId(before) && before !== "." && !isId(after)) return true;
    }
    return false;
  };
  const out = {}; let count = 0;
  for (const [file, scope] of scopes) {
    if (!scope) continue;
    const unit = file.split("?")[0];
    const picked = new Set();
    const names = Object.keys(scope);
    for (const n of names) {
      let v; try { v = scope[n]; } catch { continue; }
      if (!v || (typeof v !== "function" && typeof v !== "object")) continue;
      const s = own(v);
      if (s && INTEREST.some(x => s.includes(x))) picked.add(n);
    }
    // Reverse hop: memo / forwardRef wrappers that render a picked value
    // (the action button's forwardRef renders its class).
    const pickedNames = [...picked];
    for (const n of names) {
      if (picked.has(n)) continue;
      let v; try { v = scope[n]; } catch { continue; }
      if (v?.$$typeof !== M && v?.$$typeof !== F) continue;
      const s = own(v);
      if (pickedNames.some(p => refersTo(s, p))) picked.add(n);
    }
    // One hop: scope names the picked sources mention, kept as shape-only
    // stubs (kind, arity, data) — resolvers check their shape, not code.
    const hop = new Set();
    for (const n of picked) {
      const s = own(scope[n]);
      for (const m of s.matchAll(/[A-Za-z_$][\\w$]*/g)) if (m[0] in scope && !picked.has(m[0])) hop.add(m[0]);
    }
    const entries = [];
    for (const n of picked) { const e = entry(unit, n, scope[n]); if (e.kind !== "undefined") entries.push(e); }
    for (const n of hop) {
      const e = entry(unit, n, scope[n]);
      if (e.kind === "undefined" || e.kind === "boolean") continue;
      if (e.source !== undefined) e.source = "";
      e.stub = true;
      entries.push(e);
    }
    if (!entries.length) continue;
    out[unit] = entries;
    count += entries.length;
  }
  return { clstamp: String(window.CLSTAMP ?? ""), count, units: out };
})()`;

async function main() {
  const targets = await (await fetch(`http://${HOST}:${PORT}/json`)).json();
  const ctx = targets.find((t) => t.title === "SharedJSContext");
  if (!ctx)
    throw new Error(
      "SharedJSContext not found — is Steam running with CEF debugging?",
    );
  const ws = new WebSocket(ctx.webSocketDebuggerUrl.replace("localhost", HOST));
  await new Promise((res, rej) => {
    ws.onopen = res;
    ws.onerror = rej;
  });
  const result = await new Promise((res, rej) => {
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id !== 1) return;
      if (msg.error) rej(new Error(msg.error.message));
      else res(msg.result.result.value);
    };
    ws.send(
      JSON.stringify({
        id: 1,
        method: "Runtime.evaluate",
        params: {
          expression: `JSON.stringify(${PAGE_JS})`,
          returnByValue: true,
        },
      }),
    );
  });
  ws.close();
  const data = JSON.parse(result);
  if (data.error) throw new Error(data.error);
  mkdirSync(OUT_DIR, { recursive: true });
  const file = join(OUT_DIR, `vite-${data.clstamp || "unknown"}.json.gz`);
  const json = JSON.stringify({ clstamp: data.clstamp, units: data.units });
  writeFileSync(file, gzipSync(json, { level: 9 }));
  console.log(
    `captured ${data.count} values from ${
      Object.keys(data.units).length
    } chunk(s) -> ${file}`,
  );
}

main().catch((e) => {
  console.error(e.message);
  process.exit(1);
});
