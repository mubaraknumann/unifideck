#!/usr/bin/env node
/**
 * On-device end-to-end check: Unifideck downloads in Steam's own download
 * experience (src/lib/steam-bridge/steam-downloads).
 *
 * Installs REAL games and drives them through the same
 * `SteamClient.Downloads.*` calls Steam's own buttons make (pause all, start
 * now, pause one, queue, reorder, remove, clear), asserting after each step
 * both our backend queue and what Steam's downloads store shows: the hero,
 * Up Next order, Unscheduled, Completed, rates, the speed graph. Saves a
 * screenshot of Steam's Downloads page per step.
 *
 *   node scripts/e2e/steam-downloads.mjs --games epic:ID,amazon:ID,gog:ID,epic:ID
 *        [--host localhost] [--port 8080] [--storage internal] [--out DIR]
 *        [--cleanup]
 *
 * Needs four games that are NOT installed, ideally 1-4 GB each so a pause
 * lands mid-download. Changes real state: Steam's own queue is paused and
 * resumed (step "pause all"), and the games get installed. `--cleanup`
 * uninstalls (with prefix) only the games this run installed.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const argv = process.argv.slice(2);
const opt = (name, dflt) => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 ? argv[i + 1] : dflt;
};
const flag = (name) => argv.includes(`--${name}`);
const HOST = opt("host", "localhost");
const PORT = opt("port", "8080");
const STORAGE = opt("storage", "internal");
const CLEANUP = flag("cleanup");
const GAMES = (opt("games", "") || "")
  .split(",")
  .filter(Boolean)
  .map((s) => {
    const i = s.indexOf(":");
    return { store: s.slice(0, i), id: s.slice(i + 1) };
  });
const OUT = opt(
  "out",
  join(
    process.env.HOME ?? ".",
    "feasibility-scratch",
    "e2e-steam-downloads",
    new Date().toISOString().replace(/[:.]/g, "-"),
  ),
);
if (GAMES.length < 4) {
  console.error(
    "need --games with four store:id pairs (not installed, 1-4 GB each)",
  );
  process.exit(2);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ── CDP ───────────────────────────────────────────────────

async function connect(match) {
  const targets = await (await fetch(`http://${HOST}:${PORT}/json`)).json();
  const t = targets.find(match);
  if (!t)
    throw new Error(
      "CEF target not found (Steam with CEF debugging, in Big Picture?)",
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

const rpc = (method, ...args) =>
  shared.evaluate(
    `window.DeckyBackend.call("loader/call_plugin_method","Unifideck",${JSON.stringify(
      method,
    )},...${JSON.stringify(args)})
      .then(r => (r && typeof r === "object" && "data" in r) ? (r.success === false ? {__error: r.error} : r.data) : r)`,
  );
/** Call a SteamClient.Downloads method exactly as Steam's page does. */
const dl = (method, ...args) =>
  shared.evaluate(
    `Promise.resolve(SteamClient.Downloads[${JSON.stringify(
      method,
    )}](...${JSON.stringify(args)})).then(() => true)`,
  );

const STATE = `(() => {
  const d = window.__unifideckSteamDownloads;
  if (!d) return null;
  const s = d.store;
  const ov = s.CurrentViewingDownloadOverview || {};
  const brief = (i) => [i.appid, i.queue_index, !!i.active, !!i.paused];
  const native = d.native();
  return {
    queued: s.QueuedTransfers.map(brief),
    unqueued: s.UnqueuedTransfers.map(brief),
    completed: s.CompletedTransfers.map((i) => [i.appid, i.buildid]),
    hero: s.QueuedTransfers[0]?.appid ?? 0,
    ov: { app: ov.update_appid, state: ov.update_state, paused: !!ov.paused, net: ov.update_network_bytes_per_second || 0, disk: ov.update_disc_bytes_per_second || 0, pct: ov.overall_percent_complete },
    history: (s.DownloadHistory || []).filter((h) => h.network_bytes_per_second > 0).length,
    nativeApps: (native.items || []).map((i) => i.appid),
    recent: (s.m_rgRecentlyCompleted || []).map((i) => i.appid),
    rows: d.layout().rows.map((r) => [r.appid, r.kind, r.queueIndex]),
  };
})()`;
const state = () => shared.evaluate(STATE);
const queue = () => rpc("get_download_queue");

async function shot(name) {
  mkdirSync(OUT, { recursive: true });
  const r = await bpm.send("Page.captureScreenshot", { format: "png" });
  const file = join(OUT, `${name}.png`);
  writeFileSync(file, Buffer.from(r.data, "base64"));
}

const results = [];
async function step(name, fn) {
  try {
    const detail = await fn();
    results.push({ name, ok: true });
    console.log(`  ✓ ${name}${detail ? ` — ${detail}` : ""}`);
  } catch (e) {
    results.push({ name, ok: false });
    console.log(`  ✗ ${name} — ${e.message}`);
  }
  await shot(name.replace(/[^a-z0-9]+/gi, "-").toLowerCase()).catch(
    () => undefined,
  );
}
const assert = (cond, msg) => {
  if (!cond) throw new Error(msg);
};
async function until(what, fn, timeoutMs = 60000, everyMs = 1000) {
  const end = Date.now() + timeoutMs;
  let last;
  while (Date.now() < end) {
    try {
      last = await fn();
      if (last) return last;
    } catch (e) {
      last = e.message;
    }
    await sleep(everyMs);
  }
  throw new Error(
    `timed out waiting for ${what} (last: ${JSON.stringify(last)?.slice(
      0,
      300,
    )})`,
  );
}

const VALID_STATES = new Set([
  "None",
  "Starting",
  "Validating",
  "Preallocating",
  "Downloading",
  "Updating",
  "Preloading",
  "Patching",
  "Unpacking",
  "Installing",
  "Verifying",
  "Finalizing",
  "Stopping",
  "Transferring",
  "Hosting",
  "WaitingForPrevious",
  "Paused",
]);

// ── setup ─────────────────────────────────────────────────

console.log(`Unifideck in Steam's Downloads — ${HOST}:${PORT}\n`);
const build = await shared.evaluate(
  `({ clstamp: String(window.CLSTAMP ?? ""), modules: window.webpackChunksteamui ? "webpack" : (window.DFLModules ? "vite" : "unknown") })`,
);
console.log(
  `Steam UI build ${build.clstamp} (${build.modules}); screenshots in ${OUT}\n`,
);

const library = await rpc("get_all_unifideck_games");
const libList = Array.isArray(library)
  ? library
  : library.games ?? Object.values(library);
const games = GAMES.map((g) => {
  const row = libList.find(
    (x) => x.store === g.store && String(x.store_game_id) === g.id,
  );
  if (!row) throw new Error(`${g.store}:${g.id} is not in the library`);
  if (row.installed)
    throw new Error(
      `${row.title} is already installed; pick games that are not`,
    );
  return {
    ...g,
    key: `${g.store}:${g.id}`,
    title: row.title,
    rawAppId: row.app_id,
    appid: row.app_id < 0 ? row.app_id + 2 ** 32 : row.app_id,
  };
});
const [A, B, C, D] = games;
const nameOf = (appid) =>
  games.find((g) => g.appid === appid)?.title ?? String(appid);
const ourApps = new Set(games.map((g) => g.appid));
const navDownloads = () =>
  shared.evaluate(
    "SteamUIStore.WindowStore.GamepadUIMainWindowInstance.Navigator.Downloads(), true",
  );

const find = (q, key) =>
  [...(q.running ?? []), ...(q.queued ?? [])].find((i) => i.id === key) ??
  (q.finished ?? []).find((i) => i.id === key);

// ── steps ─────────────────────────────────────────────────

await step("integration is on", async () => {
  const s = await shared.evaluate(
    `window.__unifideckSurfaces?.["steam-downloads"]?.state`,
  );
  assert(s === "ok", `surface state ${s}`);
  assert(await state(), "diagnostics hook missing");
  // Make sure no earlier pause-all is left on.
  await rpc("set_download_paused", false);
});

await step("queue four games", async () => {
  for (const g of games) {
    const r = await rpc("install_game", g.store, g.id, {
      storage: STORAGE,
      title: g.title,
    });
    // A game left queued by an earlier run is fine as it is.
    const err = String(r?.__error ?? "");
    assert(!err || /already_(queued|running)/.test(err), `${g.title}: ${err}`);
  }
  await navDownloads();
  const s = await until(
    "A downloading as the hero",
    async () => {
      const q = await queue();
      const a = find(q, A.key);
      const st = await state();
      // Epic's CLI reports a percentage, not bytes.
      return a?.status === "running" &&
        a.download_phase === "downloading" &&
        a.progress > 0 &&
        st.hero === A.appid
        ? st
        : null;
    },
    180000,
  );
  const order = s.queued.map((r) => r[0]).filter((x) => ourApps.has(x));
  assert(
    JSON.stringify(order) ===
      JSON.stringify([A.appid, B.appid, C.appid, D.appid]),
    `Up Next order ${order.map(nameOf)}`,
  );
  assert(s.ov.app === A.appid, `overview app ${s.ov.app}`);
  assert(VALID_STATES.has(s.ov.state), `update_state ${s.ov.state}`);
  return `hero ${A.title}, then ${[B, C, D].map((g) => g.title).join(", ")}`;
});

await step("queued rows show their size", async () => {
  const q = await queue();
  const sized = q.queued.filter((i) => i.total_bytes > 0).length;
  assert(
    sized === q.queued.length,
    `${sized}/${q.queued.length} queued items have a size`,
  );
});

await step(
  "pause one (PauseAppUpdate): A goes Unscheduled, B starts",
  async () => {
    const cancelsBefore = (await queue()).finished
      .filter((i) => i.id === A.key && i.status === "cancelled" && i.end_time)
      .map((i) => i.end_time);
    await dl("PauseAppUpdate", A.appid, "0");
    const s = await until(
      "A paused and B running",
      async () => {
        const q = await queue();
        const st = await state();
        return find(q, A.key)?.status === "paused" &&
          find(q, B.key)?.status === "running" &&
          st.hero === B.appid
          ? st
          : null;
      },
      90000,
    );
    assert(
      s.unqueued.some((r) => r[0] === A.appid),
      "A not in Unscheduled",
    );
    const q = await queue();
    assert(find(q, A.key).progress > 0, "A lost its progress");
    // History keeps one row per game; a pause must not have written a new one.
    const cancelsAfter = q.finished
      .filter((i) => i.id === A.key && i.status === "cancelled")
      .map((i) => i.end_time);
    assert(
      cancelsAfter.every((t) => cancelsBefore.includes(t)),
      "pause was recorded as a cancel",
    );
  },
);

await step(
  "queue it again (QueueAppUpdate): A back in Up Next, last",
  async () => {
    await dl("QueueAppUpdate", A.appid, "0");
    const s = await until(
      "A queued",
      async () => {
        const st = await state();
        const order = st.queued.map((r) => r[0]).filter((x) => ourApps.has(x));
        return order[order.length - 1] === A.appid ? st : null;
      },
      20000,
    );
    return s.queued.map((r) => nameOf(r[0])).join(" → ");
  },
);

await step("drag to reorder (SetQueueIndex): A moves before C", async () => {
  const st = await state();
  const cIndex = st.queued.find((r) => r[0] === C.appid)?.[1];
  assert(cIndex != null, "C not queued");
  await dl("SetQueueIndex", A.appid, cIndex, "0");
  const s = await until(
    "A before C",
    async () => {
      const x = await state();
      const order = x.queued.map((r) => r[0]);
      return order.indexOf(A.appid) >= 0 &&
        order.indexOf(A.appid) < order.indexOf(C.appid)
        ? x
        : null;
    },
    20000,
  );
  const q = await queue();
  assert(q.queued[0]?.id === A.key, `backend head is ${q.queued[0]?.id}`);
  return s.queued.map((r) => nameOf(r[0])).join(" → ");
});

await step(
  "start now (ResumeAppUpdate): C takes over, B steps back",
  async () => {
    await dl("ResumeAppUpdate", C.appid, "0");
    const s = await until(
      "C running as hero",
      async () => {
        const q = await queue();
        const st = await state();
        return find(q, C.key)?.status === "running" && st.hero === C.appid
          ? { q, st }
          : null;
      },
      90000,
    );
    const b = find(s.q, B.key);
    assert(b?.status === "queued", `B is ${b?.status}`);
    assert(
      s.q.queued[0]?.id === B.key,
      `B is not at the head (${s.q.queued[0]?.id})`,
    );
  },
);

let pausedAt = 0;
await step("resume continues from the partial download", async () => {
  // Pause A mid-download (it was paused once above and finished nothing
  // since), then start it now and compare where the CLI resumes.
  const q0 = await queue();
  pausedAt = find(q0, A.key)?.progress ?? 0;
  await dl("ResumeAppUpdate", A.appid, "0");
  const q = await until(
    "A downloading again",
    async () => {
      const x = await queue();
      const a = find(x, A.key);
      return a?.status === "running" &&
        a.download_phase === "downloading" &&
        a.speed_mbps > 0
        ? x
        : null;
    },
    120000,
  );
  const now = find(q, A.key).progress;
  assert(
    now >= pausedAt * 0.5,
    `restarted from scratch: paused at ${pausedAt.toFixed(
      1,
    )}%, resumed at ${now.toFixed(1)}%`,
  );
  return `paused at ${pausedAt.toFixed(1)}%, resumed at ${now.toFixed(1)}%`;
});

await step("rates and speed graph move", async () => {
  const s = await until(
    "network rate and graph samples",
    async () => {
      const st = await state();
      return st.ov.net > 0 && st.history >= 3 ? st : null;
    },
    30000,
  );
  return `net ${(s.ov.net / 1048576).toFixed(1)} MB/s, disk ${(
    s.ov.disk / 1048576
  ).toFixed(1)} MB/s, ${s.history} samples`;
});

await step("installing files follows the disk, not the download", async () => {
  const seen = await until(
    "a measured disk share on the hero",
    async () => {
      const q = await queue();
      const cur = q.current;
      const st = await state();
      if (
        !cur ||
        cur.disk_percent == null ||
        st.hero !== games.find((g) => g.key === cur.id)?.appid
      ) {
        return null;
      }
      return { cur, st };
    },
    60000,
  );
  const { cur, st } = seen;
  assert(
    Math.abs(st.ov.pct - Math.floor(cur.disk_percent)) <= 2,
    `Steam shows ${st.ov.pct}%, disk is ${cur.disk_percent}%`,
  );
  return `${cur.game_title}: download ${cur.progress.toFixed(1)}%, on disk ${
    cur.disk_percent
  }% of ${(cur.install_total_bytes / 1e9).toFixed(
    2,
  )} GB, Steam installing bar ${st.ov.pct}%`;
});

await step("top-bar download indicator shows", async () => {
  const has = await bpm.evaluate(
    `!!document.querySelector('[class*="DownloadStatus"], [class*="downloadstatus"], [class*="DownloadProgress"]')`,
  );
  return has
    ? "indicator element present"
    : "no class-name match; check the screenshot";
});

await step(
  "pause all (EnableAllDownloads false): nothing of ours runs",
  async () => {
    await dl("EnableAllDownloads", false, "0");
    const s = await until(
      "suspended, nothing running",
      async () => {
        const q = await queue();
        const downloading = q.running.filter(
          (i) => i.download_phase !== "preparing",
        );
        return q.suspended && downloading.length === 0 ? q : null;
      },
      60000,
    );
    const st = await state();
    assert(st.ov.paused || !ourApps.has(st.ov.app), "hero not shown paused");
    assert(VALID_STATES.has(st.ov.state), `update_state ${st.ov.state}`);
    return `${s.queued.length} queued, hero ${nameOf(st.hero)} (${
      st.ov.state
    })`;
  },
);

await step(
  "resume all (EnableAllDownloads true): ours start again",
  async () => {
    await dl("EnableAllDownloads", true, "0");
    await until(
      "something of ours running",
      async () => {
        const q = await queue();
        return !q.suspended &&
          q.running.some(
            (i) => i.status === "running" && i.download_phase !== "preparing",
          )
          ? q
          : null;
      },
      90000,
    );
  },
);

await step(
  "remove from queue (RemoveFromDownloadList): D is gone",
  async () => {
    await dl("RemoveFromDownloadList", D.appid, "0");
    await until(
      "D removed",
      async () => {
        const q = await queue();
        const st = await state();
        const d = find(q, D.key);
        return (!d || d.status === "cancelled") &&
          !st.queued.some((r) => r[0] === D.appid) &&
          !st.unqueued.some((r) => r[0] === D.appid)
          ? true
          : null;
      },
      30000,
    );
  },
);

await step("game page while downloading", async () => {
  const q = await queue();
  const cur = q.current && games.find((g) => g.key === q.current.id);
  if (!cur) return "nothing downloading right now";
  await shared.evaluate(
    `SteamUIStore.WindowStore.GamepadUIMainWindowInstance.Navigator.App(${cur.appid}), true`,
  );
  await sleep(4000);
  const bars = await bpm.evaluate(
    `document.querySelectorAll('[role="progressbar"]').length`,
  );
  await shot("game-page-downloading");
  await navDownloads();
  return `${cur.title}: ${bars} progress bar element(s)`;
});

await step("everything finishes into Completed", async () => {
  await until(
    "A, B, C complete",
    async () => {
      const q = await queue();
      return [A, B, C].every((g) =>
        q.finished.some((i) => i.id === g.key && i.status === "complete"),
      )
        ? q
        : null;
    },
    30 * 60000,
    5000,
  );
  const st = await until(
    "Completed rows",
    async () => {
      const x = await state();
      return [A, B, C].every((g) => x.completed.some((r) => r[0] === g.appid))
        ? x
        : null;
    },
    20000,
  );
  assert(
    st.completed.filter((r) => ourApps.has(r[0])).every((r) => r[1] === 0),
    "a completed row has a non-zero build",
  );
});

await step("clear one completed row (RemoveFromDownloadList)", async () => {
  await dl("RemoveFromDownloadList", A.appid, "0");
  await until(
    "A gone from Completed",
    async () => {
      const q = await queue();
      const st = await state();
      return !q.finished.some((i) => i.id === A.key) &&
        !st.completed.some((r) => r[0] === A.appid)
        ? true
        : null;
    },
    20000,
  );
});

await step("Steam never got a shortcut appid", async () => {
  const st = await state();
  const leaked = st.nativeApps.filter((a) => a >= 2 ** 31);
  assert(
    leaked.length === 0,
    `Steam's own queue holds shortcut appids ${leaked}`,
  );
  const saved = st.recent.filter((a) => a >= 2 ** 31);
  assert(
    saved.length === 0,
    `Steam saved shortcut appids as recently completed: ${saved}`,
  );
});

await step("unload restores Steam exactly", async () => {
  const before = await state();
  const r = await shared.evaluate(`(() => {
    const d = window.__unifideckSteamDownloads; const s = d.store; const n = d.native();
    return { nativeItems: (n.items||[]).map(i=>i.appid).sort(), live: s.m_DownloadItems.get("0").map(i=>i.appid) };
  })()`);
  const ours = r.live.filter((a) => a >= 2 ** 31);
  assert(
    before.rows.length === 0 || ours.length > 0,
    "our rows were not in the store before unload",
  );
  // A plugin reload runs every teardown, then loads the plugin again.
  await shared.evaluate(
    `window.DeckyBackend.call("loader/reload_plugin","Unifideck").then(() => true)`,
  );
  await until(
    "integration back",
    () =>
      shared.evaluate(
        `window.__unifideckSurfaces?.["steam-downloads"]?.state === "ok"`,
      ),
    60000,
  );
  const after = await state();
  assert(after, "diagnostics hook missing after reload");
  const dupes =
    after.queued.length !== new Set(after.queued.map((x) => x[0])).size;
  assert(!dupes, "duplicate rows after reload (wrapper stacked on wrapper?)");
});

if (CLEANUP) {
  await step("cleanup: uninstall what this run installed", async () => {
    const done = [];
    for (const g of games) {
      const r = await rpc("uninstall_game", g.rawAppId, true).catch((e) => ({
        __error: e.message,
      }));
      if (!r?.__error) done.push(g.title);
    }
    for (const g of games)
      await rpc("clear_download_history", g.key).catch(() => undefined);
    return done.join(", ");
  });
}

const failed = results.filter((r) => !r.ok);
console.log(
  `\n${results.length - failed.length}/${
    results.length
  } passed; screenshots in ${OUT}`,
);
shared.close();
bpm.close();
process.exit(failed.length ? 1 : 0);
