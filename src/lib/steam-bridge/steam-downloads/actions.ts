/**
 * Steam's download actions, routed. Pure routing, no Steam access.
 *
 * Steam's rows act through `SteamClient.Downloads.*` with the row's appid.
 * For one of our rows the call is answered by our backend and NEVER reaches
 * Steam's native side: a shortcut appid must not enter Steam's download
 * queue (CLAUDE.md rule 9). For Steam's own rows the call goes through,
 * with the queue index translated back past our rows.
 *
 * Calls measured on the running client (2026-12-02):
 *   hero pause / resume        EnableAllDownloads(enable, clientId)
 *   row download icon          ResumeAppUpdate(appid, clientId)   ("start now")
 *   row X                      RemoveFromDownloadList(appid, clientId)
 *   drag in Up Next            SetQueueIndex(appid, index, clientId)
 */
import type { DownloadItem, DownloadQueueInfo } from "../../../types/downloads";
import type { Layout, OurRow } from "./feed";
import { LOCAL_CLIENT } from "./steam-types";

export interface DownloadRpc {
  pause(item: DownloadItem): Promise<unknown>;
  resume(item: DownloadItem, startNow: boolean): Promise<unknown>;
  setPaused(paused: boolean): Promise<unknown>;
  move(item: DownloadItem, index: number): Promise<unknown>;
  cancel(item: DownloadItem): Promise<unknown>;
  clearHistory(item: DownloadItem): Promise<unknown>;
}

export type Route =
  /** Ours: answered here, never passed to Steam. */
  | { kind: "ours"; run: () => Promise<unknown> }
  /** Steam's: pass to Steam with these arguments. */
  | { kind: "native"; args: unknown[] }
  /** Steam's, plus a side effect on ours (pause all). */
  | { kind: "both"; args: unknown[]; run: () => Promise<unknown> };

export interface RouteContext {
  layout: Layout;
  queue: DownloadQueueInfo | null;
  rpc: DownloadRpc;
  /** Asks the user before a cancel that discards partial files; resolves
   *  true to go ahead. Steam's own X keeps a download's progress, ours
   *  deletes it, so the press on Steam's page must ask like our panel does.
   *  Absent (tests): cancel without asking. */
  confirmCancel?: (item: DownloadItem) => Promise<boolean>;
}

const isLocal = (client: unknown) =>
  client === undefined || client === null || String(client) === LOCAL_CLIENT;

function rowOf(ctx: RouteContext, appid: unknown): OurRow | null {
  const n = Number(appid);
  if (!Number.isFinite(n)) return null;
  return ctx.layout.rows.find((r) => r.appid === n) ?? null;
}

const done = () => Promise.resolve();

/** Backend index of the pending item now shown at Steam index `idx`. */
function backendIndexAt(ctx: RouteContext, idx: number): number {
  const queued = ctx.layout.rows
    .filter((r) => r.kind === "queued")
    .sort((a, b) => a.queueIndex - b.queueIndex);
  if (queued.length === 0) return 0;
  const first = queued[0].queueIndex;
  const pos = Math.max(0, Math.min(idx - first, queued.length - 1));
  const target = queued[pos].item.id;
  const all = ctx.queue?.queued ?? [];
  const at = all.findIndex((i) => i.id === target);
  return at < 0 ? 0 : at;
}

function routeOurQueueIndex(
  ctx: RouteContext,
  row: OurRow,
  idx: number,
): Route {
  const { rpc } = ctx;
  if (idx < 0) {
    return { kind: "ours", run: () => rpc.pause(row.item) };
  }
  if (idx === 0 && row.kind !== "hero") {
    return { kind: "ours", run: () => rpc.resume(row.item, true) };
  }
  if (row.kind === "paused") {
    const to = backendIndexAt(ctx, idx);
    return {
      kind: "ours",
      run: () => rpc.resume(row.item, false).then(() => rpc.move(row.item, to)),
    };
  }
  if (row.kind !== "queued") return { kind: "ours", run: done };
  const to = backendIndexAt(ctx, idx);
  return { kind: "ours", run: () => rpc.move(row.item, to) };
}

/** Steam index for one of Steam's own rows, with our rows taken out. */
function nativeIndex(layout: Layout, idx: number): number {
  const last = Math.max(0, layout.nativeQueue.length - 1);
  return Math.max(0, Math.min(idx - layout.nativeShift, last));
}

function routeOurs(
  method: string,
  args: unknown[],
  row: OurRow,
  ctx: RouteContext,
): Route {
  const { rpc } = ctx;
  switch (method) {
    case "PauseAppUpdate":
      return { kind: "ours", run: () => rpc.pause(row.item) };
    case "ResumeAppUpdate":
      return { kind: "ours", run: () => rpc.resume(row.item, true) };
    case "QueueAppUpdate":
      return { kind: "ours", run: () => rpc.resume(row.item, false) };
    case "RemoveFromDownloadList":
      return {
        kind: "ours",
        run: async () => {
          if (row.kind === "completed") return rpc.clearHistory(row.item);
          if (ctx.confirmCancel && !(await ctx.confirmCancel(row.item))) return;
          return rpc.cancel(row.item);
        },
      };
    case "SetQueueIndex":
      return routeOurQueueIndex(ctx, row, Number(args[1]));
    case "MoveAppUpdateUp":
    case "MoveAppUpdateDown": {
      if (row.kind !== "queued") return { kind: "ours", run: done };
      const step = method === "MoveAppUpdateUp" ? -1 : 1;
      return routeOurQueueIndex(ctx, row, row.queueIndex + step);
    }
    default:
      // SetLaunchOnUpdateComplete and anything newer: nothing of ours to do,
      // and it must not reach Steam with our appid.
      return { kind: "ours", run: done };
  }
}

/** Where a `SteamClient.Downloads[method](...args)` call goes. */
export function routeDownloadsCall(
  method: string,
  args: unknown[],
  ctx: RouteContext,
): Route {
  if (method === "EnableAllDownloads") {
    if (!isLocal(args[1])) return { kind: "native", args };
    const enable = Boolean(args[0]);
    return { kind: "both", args, run: () => ctx.rpc.setPaused(!enable) };
  }
  const row = rowOf(ctx, args[0]);
  if (row) return routeOurs(method, args, row, ctx);
  if (
    method === "SetQueueIndex" &&
    isLocal(args[2]) &&
    ctx.layout.rows.length > 0
  ) {
    const translated = [...args];
    translated[1] = nativeIndex(ctx.layout, Number(args[1]));
    return { kind: "native", args: translated };
  }
  return { kind: "native", args };
}
