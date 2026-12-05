/**
 * Steam's download actions on our rows reach our backend and never Steam;
 * Steam's own calls get their queue index translated past our rows.
 */
import { describe, expect, it, vi } from "vitest";
import { routeDownloadsCall, type DownloadRpc, type RouteContext } from "./actions";
import { layout } from "./feed";
import { input, ours, queue, steamItem, steamOverview } from "./test-helpers";

const A = 3_000_000_001;
const B = 3_000_000_002;
const C = 3_000_000_003;
const D = 3_000_000_004;
const STEAM1 = 570;
const STEAM2 = 730;

function rpc(): DownloadRpc & Record<string, ReturnType<typeof vi.fn>> {
  const ok = () => vi.fn(() => Promise.resolve({ success: true }));
  return {
    pause: ok(),
    resume: ok(),
    setPaused: ok(),
    move: ok(),
    cancel: ok(),
    clearHistory: ok(),
  } as never;
}

const runningA = ours("1", { status: "running" });
const q = queue({
  current: runningA,
  active: [runningA],
  queued: [ours("2"), ours("9", { status: "paused" }), ours("3")],
  finished: [ours("4", { status: "complete" })],
});
const native = {
  items: [steamItem(STEAM1, { queue_index: 0 }), steamItem(STEAM2, { queue_index: 1 })],
  overview: steamOverview(),
};

function ctx(r = rpc(), qq = q, nat = native): RouteContext & { rpc: ReturnType<typeof rpc> } {
  return { layout: layout(input(qq, nat)), queue: qq, rpc: r };
}

async function runOurs(method: string, args: unknown[], c = ctx()) {
  const route = routeDownloadsCall(method, args, c);
  expect(route.kind).toBe("ours");
  if (route.kind === "ours") await route.run();
  return c.rpc;
}

describe("our rows never reach Steam", () => {
  it.each([
    ["PauseAppUpdate", [A, "0"]],
    ["ResumeAppUpdate", [B, "0"]],
    ["QueueAppUpdate", [B, "0"]],
    ["RemoveFromDownloadList", [B, "0"]],
    ["SetQueueIndex", [C, 3, "0"]],
    ["MoveAppUpdateUp", [C, "0"]],
    ["MoveAppUpdateDown", [B, "0"]],
    ["SetLaunchOnUpdateComplete", [A, true]],
    ["SomeFutureMethod", [A]],
  ])("%s", (method, args) => {
    expect(routeDownloadsCall(method, args, ctx()).kind).toBe("ours");
  });
});

describe("row actions", () => {
  it("pause / start now / queue", async () => {
    expect((await runOurs("PauseAppUpdate", [A, "0"])).pause).toHaveBeenCalledWith(runningA);
    const r = await runOurs("ResumeAppUpdate", [B, "0"]);
    expect(r.resume).toHaveBeenCalledWith(expect.objectContaining({ game_id: "2" }), true);
    const r2 = await runOurs("QueueAppUpdate", [3_000_000_009, "0"]);
    expect(r2.resume).toHaveBeenCalledWith(expect.objectContaining({ game_id: "9" }), false);
  });

  it("remove cancels a pending row and clears a completed one", async () => {
    expect((await runOurs("RemoveFromDownloadList", [B, "0"])).cancel).toHaveBeenCalled();
    const r = await runOurs("RemoveFromDownloadList", [D, "0"]);
    expect(r.clearHistory).toHaveBeenCalledWith(expect.objectContaining({ game_id: "4" }));
    expect(r.cancel).not.toHaveBeenCalled();
  });

  it("remove asks first, and a declined confirm leaves the download", async () => {
    const declined = { ...ctx(), confirmCancel: vi.fn(() => Promise.resolve(false)) };
    expect(
      (await runOurs("RemoveFromDownloadList", [B, "0"], declined)).cancel,
    ).not.toHaveBeenCalled();
    expect(declined.confirmCancel).toHaveBeenCalled();
    const accepted = { ...ctx(), confirmCancel: vi.fn(() => Promise.resolve(true)) };
    expect((await runOurs("RemoveFromDownloadList", [B, "0"], accepted)).cancel).toHaveBeenCalled();
  });

  it("clearing a completed row never asks", async () => {
    const c = { ...ctx(), confirmCancel: vi.fn(() => Promise.resolve(false)) };
    expect((await runOurs("RemoveFromDownloadList", [D, "0"], c)).clearHistory).toHaveBeenCalled();
    expect(c.confirmCancel).not.toHaveBeenCalled();
  });

  it("appid may arrive as a string", async () => {
    expect((await runOurs("PauseAppUpdate", [String(A), "0"])).pause).toHaveBeenCalled();
  });
});

describe("queue index on our rows", () => {
  // Steam index layout: 0 = A (hero), 1-2 = Steam's, 3 = B, 4 = C; 9 is paused.
  it("drag to the top starts now", async () => {
    const r = await runOurs("SetQueueIndex", [C, 0, "0"]);
    expect(r.resume).toHaveBeenCalledWith(expect.objectContaining({ game_id: "3" }), true);
  });

  it("drag within our block moves in the backend queue (paused items counted)", async () => {
    const r = await runOurs("SetQueueIndex", [C, 3, "0"]);
    // C takes B's place: B is at backend index 0.
    expect(r.move).toHaveBeenCalledWith(expect.objectContaining({ game_id: "3" }), 0);
    const r2 = await runOurs("SetQueueIndex", [B, 4, "0"]);
    // B takes C's place: C is at backend index 2 (after the paused 9).
    expect(r2.move).toHaveBeenCalledWith(expect.objectContaining({ game_id: "2" }), 2);
  });

  it("a drag into Steam's block lands at the start of ours", async () => {
    const r = await runOurs("SetQueueIndex", [C, 1, "0"]);
    expect(r.move).toHaveBeenCalledWith(expect.objectContaining({ game_id: "3" }), 0);
  });

  it("move up / down", async () => {
    const r = await runOurs("MoveAppUpdateUp", [C, "0"]);
    expect(r.move).toHaveBeenCalledWith(expect.objectContaining({ game_id: "3" }), 0);
    const r2 = await runOurs("MoveAppUpdateDown", [B, "0"]);
    expect(r2.move).toHaveBeenCalledWith(expect.objectContaining({ game_id: "2" }), 2);
  });

  it("dragging a paused row into the queue resumes then moves it", async () => {
    const r = await runOurs("SetQueueIndex", [3_000_000_009, 4, "0"]);
    expect(r.resume).toHaveBeenCalledWith(expect.objectContaining({ game_id: "9" }), false);
    expect(r.move).toHaveBeenCalledWith(expect.objectContaining({ game_id: "9" }), 2);
  });

  it("dragging out of the queue pauses", async () => {
    const r = await runOurs("SetQueueIndex", [B, -1, "0"]);
    expect(r.pause).toHaveBeenCalled();
  });

  it("the hero and completed rows cannot be moved", async () => {
    const r = await runOurs("SetQueueIndex", [A, 3, "0"]);
    expect(r.move).not.toHaveBeenCalled();
    const r2 = await runOurs("SetQueueIndex", [D, 3, "0"]);
    expect(r2.move).not.toHaveBeenCalled();
  });
});

describe("Steam's own rows", () => {
  it("pass through unchanged when we have no rows", () => {
    const c = ctx(rpc(), queue(), native);
    expect(routeDownloadsCall("SetQueueIndex", [STEAM2, 0, "0"], c)).toEqual({
      kind: "native",
      args: [STEAM2, 0, "0"],
    });
    expect(routeDownloadsCall("PauseAppUpdate", [STEAM1, "0"], c)).toEqual({
      kind: "native",
      args: [STEAM1, "0"],
    });
  });

  it("queue index is translated past our hero and clamped to Steam's queue", () => {
    const c = ctx();
    expect(routeDownloadsCall("SetQueueIndex", [STEAM2, 1, "0"], c)).toEqual({
      kind: "native",
      args: [STEAM2, 0, "0"],
    });
    expect(routeDownloadsCall("SetQueueIndex", [STEAM1, 2, "0"], c)).toEqual({
      kind: "native",
      args: [STEAM1, 1, "0"],
    });
    expect(routeDownloadsCall("SetQueueIndex", [STEAM1, 4, "0"], c)).toEqual({
      kind: "native",
      args: [STEAM1, 1, "0"],
    });
    expect(routeDownloadsCall("SetQueueIndex", [STEAM2, 0, "0"], c)).toEqual({
      kind: "native",
      args: [STEAM2, 0, "0"],
    });
  });

  it("a remote client's queue is never translated", () => {
    expect(routeDownloadsCall("SetQueueIndex", [STEAM2, 1, "7656"], ctx())).toEqual({
      kind: "native",
      args: [STEAM2, 1, "7656"],
    });
  });
});

describe("pause all", () => {
  it("pauses both queues, locally", async () => {
    const c = ctx();
    const route = routeDownloadsCall("EnableAllDownloads", [false, "0"], c);
    expect(route.kind).toBe("both");
    if (route.kind === "both") {
      expect(route.args).toEqual([false, "0"]);
      await route.run();
    }
    expect(c.rpc.setPaused).toHaveBeenCalledWith(true);
    const resume = routeDownloadsCall("EnableAllDownloads", [true], c);
    if (resume.kind === "both") await resume.run();
    expect(c.rpc.setPaused).toHaveBeenLastCalledWith(false);
  });

  it("a remote client's pause is Steam's alone", () => {
    expect(routeDownloadsCall("EnableAllDownloads", [false, "7656"], ctx()).kind).toBe("native");
  });
});
