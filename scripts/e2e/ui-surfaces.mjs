#!/usr/bin/env node
/**
 * On-device check: every Unifideck Steam UI surface renders.
 *
 * Drives the running Steam client over its CEF debugger (Gaming Mode / Big
 * Picture) and asserts each surface we inject into, on whichever Steam
 * build is installed (webpack stable or Vite beta). Exits non-zero on any
 * failure and saves a screenshot per step.
 *
 *   node scripts/e2e/ui-surfaces.mjs [--host localhost] [--port 8080]
 *                                     [--app <shortcut appid>] [--out <dir>]
 *
 * Needs Steam with CEF debugging, the Unifideck app or the Unifideck Decky plugin, and at least
 * one installed Unifideck game (picked from the Installed tab unless --app).
 * It only navigates and opens/closes the game menu; it never launches,
 * installs or uninstalls anything.
 */
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const argv = process.argv.slice(2);
const opt = (name, dflt) => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 ? argv[i + 1] : dflt;
};
const HOST = opt("host", "localhost");
const PORT = opt("port", "8080");
const OUT = opt(
  "out",
  join(
    process.env.HOME ?? ".",
    "feasibility-scratch",
    "e2e-ui-surfaces",
    new Date().toISOString().replace(/[:.]/g, "-"),
  ),
);
let APP = opt("app", null);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ── minimal CDP client ─────────────────────────────────────

async function connect(match) {
  const targets = await (await fetch(`http://${HOST}:${PORT}/json`)).json();
  const t = targets.find(match);
  if (!t)
    throw new Error(
      "CEF target not found (is Steam running with CEF debugging, in Big Picture?)",
    );
  const ws = new WebSocket(t.webSocketDebuggerUrl.replace("localhost", HOST));
  await new Promise((res, rej) => {
    ws.onopen = res;
    ws.onerror = () => rej(new Error("CDP connect failed"));
  });
  let id = 0;
  const pending = new Map();
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    const p = pending.get(m.id);
    if (!p) return;
    pending.delete(m.id);
    m.error ? p.rej(new Error(m.error.message)) : p.res(m.result);
  };
  const send = (method, params = {}) =>
    new Promise((res, rej) => {
      const n = ++id;
      pending.set(n, { res, rej });
      ws.send(JSON.stringify({ id: n, method, params }));
    });
  const evaluate = async (expr) => {
    const r = await send("Runtime.evaluate", {
      expression: expr,
      returnByValue: true,
      awaitPromise: true,
    });
    if (r.exceptionDetails)
      throw new Error(
        r.exceptionDetails.exception?.description ?? "eval failed",
      );
    return r.result.value;
  };
  return { send, evaluate, close: () => ws.close() };
}

const shared = await connect((t) => t.title === "SharedJSContext");
const bpm = await connect((t) => t.title === "Steam Big Picture Mode");

const NAV = (path) =>
  shared.evaluate(`(() => {
    const s = window.SteamUIStore;
    const w = s?.GetFocusedWindowInstance?.() ?? s?.WindowStore?.GamepadUIMainWindowInstance;
    w.Navigate(${JSON.stringify(path)}); return true;
  })()`);

async function shot(name) {
  mkdirSync(OUT, { recursive: true });
  const r = await bpm.send("Page.captureScreenshot", { format: "png" });
  const file = join(OUT, `${name}.png`);
  writeFileSync(file, Buffer.from(r.data, "base64"));
  return file;
}

/**
 * Safety net: if an uninstall confirmation is open, press its Cancel and
 * report it. This script must never uninstall anything.
 */
async function cancelUninstallDialog() {
  return bpm.evaluate(`(() => {
    const title = [...document.querySelectorAll("div")].find(
      (e) => e.children.length === 0 && /Confirm Uninstall/i.test(e.textContent),
    );
    if (!title) return false;
    let box = title;
    const cancelIn = (el) =>
      [...el.querySelectorAll("button,[role=button],.DialogButton")].find(
        (b) => b.textContent.trim() === "Cancel",
      );
    while (box && !cancelIn(box)) box = box.parentElement;
    cancelIn(box)?.click();
    return true;
  })()`);
}

/** Without Decky: the class from our own table for this Steam build. */
function menuClassFromTable(clstamp) {
  const dir = new URL(
    "../../src/lib/steam-bridge/steam-modules/class-tables/",
    import.meta.url,
  );
  const newest = readdirSync(dir)
    .filter((f) => /^\d+\.json$/.test(f) && parseInt(f) <= Number(clstamp))
    .sort((a, b) => parseInt(b) - parseInt(a))[0];
  if (!newest) return null;
  const { maps } = JSON.parse(readFileSync(new URL(newest, dir), "utf8"));
  for (const [keys, classes] of maps) {
    const k = keys.split(" ");
    if (!["PlayBar", "StickyHeader", "MenuButton"].every((x) => k.includes(x)))
      continue;
    return classes.split("|")[k.indexOf("MenuButton")].split(" ")[0];
  }
  return null;
}

// ── checks ─────────────────────────────────────────────────

const results = [];
async function check(name, fn) {
  try {
    const detail = await fn();
    results.push({ name, ok: true, detail });
    console.log(`  ✓ ${name}${detail ? ` — ${detail}` : ""}`);
  } catch (e) {
    results.push({ name, ok: false, detail: e.message });
    console.log(`  ✗ ${name} — ${e.message}`);
  }
}
const assert = (cond, msg) => {
  if (!cond) throw new Error(msg);
};

console.log(`Unifideck UI surfaces — ${HOST}:${PORT}\n`);

const build = await shared.evaluate(`({
  clstamp: String(window.CLSTAMP ?? ""),
  modules: window.webpackChunksteamui ? "webpack" : (window.DFLModules ? "vite" : "unknown"),
})`);
console.log(`Steam UI build ${build.clstamp} (${build.modules})\n`);

await check("boot surfaces report ok", async () => {
  const t = await shared.evaluate("window.__unifideckSurfaces ?? null");
  assert(t, "window.__unifideckSurfaces missing (plugin not loaded?)");
  for (const s of [
    "native-app-details",
    "tile-store-badges",
    "game-context-menu",
    "native-artwork",
    // Our downloads in Steam's Downloads page; the full scenario (installs
    // real games) is scripts/e2e/steam-downloads.mjs.
    "steam-downloads",
  ]) {
    assert(t[s], `${s} never reported`);
    assert(
      t[s].state === "ok" || t[s].state === "not-needed",
      `${s} is ${t[s].state}: ${t[s].detail ?? ""}`,
    );
  }
  return `${Object.keys(t).length} reported`;
});

await check("library tabs injected", async () => {
  // Right after a plugin (re)load the tabs wait for the game cache, so
  // re-open the tab until it appears (up to 45 s).
  let tabs = [];
  let sel;
  for (let i = 0; i < 9; i++) {
    await NAV("/library/home");
    await sleep(1000);
    await NAV("/library/tab/unifideck-installed");
    await sleep(4000);
    tabs = await bpm.evaluate(
      `[...document.querySelectorAll("[role=tab]")].map(e => ({ t: e.textContent.trim(), sel: e.getAttribute("aria-selected") }))`,
    );
    sel = tabs.find((x) => x.sel === "true");
    const ours = await bpm.evaluate(
      `document.querySelectorAll("[data-unifideck-badge]").length`,
    );
    if (sel && /^Installed/i.test(sel.t) && ours > 0) break;
  }
  assert(tabs.length > 3, `only ${tabs.length} tabs`);
  assert(
    sel && /^Installed/i.test(sel.t),
    `selected tab is ${sel?.t ?? "none"} (Unifideck Installed tab missing?)`,
  );
  await shot("01-library-tabs");
  return `${tabs.length} tabs`;
});

await check("store badges on library tiles", async () => {
  const n = await bpm.evaluate(
    `document.querySelectorAll("[data-unifideck-badge]").length`,
  );
  assert(n > 0, "no [data-unifideck-badge] on any tile");
  return `${n} badges`;
});

if (!APP) {
  APP = await bpm.evaluate(`(() => {
    for (const el of document.querySelectorAll("[data-unifideck-badge]")) {
      const k = Object.keys(el).find(k => k.startsWith("__reactFiber$"));
      for (let f = el[k]; f; f = f.return) {
        const app = f.memoizedProps?.app ?? f.memoizedProps?.overview;
        if (app && typeof app.appid === "number") {
          if (app.BIsModOrShortcut?.()) return app.appid;
          break;
        }
      }
    }
    return null;
  })()`);
}

await check("native game page", async () => {
  assert(APP, "no Unifideck game found (pass --app <appid>)");
  await NAV(`/library/app/${APP}`);
  // The play bar row is patched by a probe on first paint, then re-renders.
  let d = {};
  for (let i = 0; i < 16; i++) {
    await sleep(500);
    d = await bpm.evaluate(`({
      legacy: document.querySelectorAll(".unifideck-hide-native-play,.unifideck-play-btn").length,
      stats: document.querySelectorAll("[data-unifideck-stats]").length,
    })`);
    if (d.stats) break;
  }
  assert(
    d.legacy === 0,
    "legacy game page markers present (native App-Details not active)",
  );
  assert(
    d.stats > 0,
    "our stats are not in Steam's play bar (row patch not live)",
  );
  await shot("02-game-page");
  return `app ${APP}`;
});

await check(
  "play bar: health, Uninstall (cloud line when the game has one)",
  async () => {
    const t = await shared.evaluate(
      "window.__unifideckSurfaces?.['native-play-bar'] ?? null",
    );
    assert(t, "native-play-bar never reported (row probe did not run)");
    assert(
      t.state === "ok",
      `native-play-bar is ${t.state}: ${t.detail ?? ""}`,
    );
    const d = await bpm.evaluate(`({
    uninstall: document.querySelectorAll("[data-unifideck-uninstall]").length,
    cloud: document.querySelectorAll(".unifideck-cloud-row").length,
  })`);
    // Picked from the Installed tab, so the trash button must be there.
    assert(d.uninstall > 0, "no Uninstall button in the play bar");
    return `row + section patched; cloud line ${
      d.cloud ? "shown" : "not applicable for this game"
    }`;
  },
);

await check("Game Info tab", async () => {
  await NAV(`/library/app/${APP}/tab/GameInfo`);
  await sleep(2500);
  const t = await shared.evaluate("window.__unifideckSurfaces");
  const bad = Object.entries(t).filter(
    ([k, v]) => k.startsWith("native-part:") && v.state !== "ok",
  );
  assert(!bad.length, bad.map(([k, v]) => `${k}=${v.state}`).join(", "));
  await shot("03-game-info");
  return `${
    Object.keys(t).filter((k) => k.startsWith("native-part:")).length
  } parts ok`;
});

await check("game menu items", async () => {
  await NAV(`/library/app/${APP}`);
  await sleep(1500);
  // The gear is the last play-bar button with Steam's MenuButton class
  // (the controller button shares it). Decky exposes the class on every
  // version it ships.
  const menuClass =
    (await shared.evaluate(
      "window.DFL?.playSectionClasses?.MenuButton ?? null",
    )) ?? menuClassFromTable(build.clstamp);
  assert(menuClass, "MenuButton class unknown (neither Decky nor our table)");
  // Our own play-bar buttons (Uninstall) also wear Steam's button classes:
  // never click anything inside our markup.
  const opened = await bpm.evaluate(`(() => {
    const btns = [...document.querySelectorAll(${JSON.stringify(
      "." + menuClass,
    )})].filter((b) => !b.closest("[data-unifideck-uninstall]"));
    btns[btns.length - 1]?.click();
    return btns.length > 0;
  })()`);
  assert(opened, "gear button not found");
  await sleep(1500);
  if (await cancelUninstallDialog()) {
    throw new Error(
      "clicked an Uninstall button instead of the gear (dialog cancelled, nothing removed)",
    );
  }
  const items = await bpm.evaluate(
    `[...document.querySelectorAll("div")].filter(e => e.children.length === 0 && /^(Uninstall|Change executable…|Properties\\.\\.\\.)$/.test(e.textContent.trim())).map(e => e.textContent.trim())`,
  );
  await shot("04-game-menu");
  await bpm.evaluate(
    `[...document.querySelectorAll("div")].find(e => e.children.length === 0 && e.textContent.trim() === "Cancel")?.click()`,
  );
  assert(items.includes("Properties..."), "game menu did not open");
  assert(
    items.some((i) => i === "Uninstall" || i.startsWith("Change executable")),
    `no Unifideck item in ${items.join(", ")}`,
  );
  return items.join(", ");
});

await cancelUninstallDialog();
await NAV("/library/home");
shared.close();
bpm.close();

const failed = results.filter((r) => !r.ok);
writeFileSync(
  join(OUT, "results.json"),
  JSON.stringify({ build, app: APP, results }, null, 1),
);
console.log(
  `\n${results.length - failed.length}/${
    results.length
  } passed — screenshots in ${OUT}`,
);
process.exit(failed.length ? 1 : 0);
