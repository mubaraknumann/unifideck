/**
 * Our queue as Steam download rows: who gets the hero, queue order, the
 * Unscheduled and Completed sections, and what Steam must never see.
 */
import { describe, expect, it } from "vitest";
import {
  STEAM_UPDATE_STATES,
  installPercentOf,
  layout,
  mergeHistory,
  mergeItems,
  mergeOverview,
  ratesOf,
  stagesOf,
  stateOf,
  steamItemOf,
} from "./feed";
import { Stage } from "./steam-types";
import { GB, input, ours, queue, steamItem, steamOverview } from "./test-helpers";

const A = 3_000_000_001;
const B = 3_000_000_002;
const C = 3_000_000_003;
const STEAM1 = 570;
const STEAM2 = 730;

const running = ours("1", {
  status: "running",
  progress_percent: 45.6,
  downloaded_bytes: 0.9 * GB,
  total_bytes: 2 * GB,
  speed_mbps: 20,
  disk_mbps: 22,
  eta_seconds: 55,
  start_time: 1000,
});

describe("layout", () => {
  it("ours takes the hero while Steam is idle and Steam's queue shifts down", () => {
    const lay = layout(
      input(queue({ current: running, active: [running], queued: [ours("2")] }), {
        items: [steamItem(STEAM1, { queue_index: 0 }), steamItem(STEAM2, { queue_index: 1 })],
        overview: steamOverview(),
      }),
    );
    expect(lay.hero?.appid).toBe(A);
    expect(lay.nativeShift).toBe(1);
    expect(lay.nativeQueue).toEqual([STEAM1, STEAM2]);
    expect(lay.rows.map((r) => [r.appid, r.kind, r.queueIndex])).toEqual([
      [A, "hero", 0],
      [B, "queued", 3],
    ]);
  });

  it("Steam keeps the hero while it downloads; ours waits after Steam's queue", () => {
    const lay = layout(
      input(queue({ current: running, active: [running], queued: [ours("2")] }), {
        items: [steamItem(STEAM1, { queue_index: 0, active: true })],
        overview: steamOverview({ update_appid: STEAM1 }),
      }),
    );
    expect(lay.hero).toBeNull();
    expect(lay.nativeShift).toBe(0);
    expect(lay.rows.map((r) => [r.appid, r.kind, r.queueIndex])).toEqual([
      [A, "running", 1],
      [B, "queued", 2],
    ]);
  });

  it("paused items are Unscheduled, finished installs are Completed", () => {
    const lay = layout(
      input(
        queue({
          queued: [ours("2", { status: "paused" }), ours("3")],
          finished: [
            ours("4", { status: "complete", end_time: 50 }),
            ours("5", { status: "failed" }),
            ours("6", { status: "cancelled" }),
          ],
        }),
      ),
    );
    expect(lay.hero).toBeNull();
    expect(lay.rows.map((r) => [r.appid, r.kind, r.queueIndex])).toEqual([
      [C, "queued", 0],
      [B, "paused", -1],
      [3_000_000_004, "completed", -1],
    ]);
  });

  it("pause-all with nothing running shows the head of our queue as a paused hero", () => {
    const lay = layout(
      input(queue({ queued: [ours("2"), ours("3")], suspended: true }), {
        overview: steamOverview(),
      }),
    );
    expect(lay.hero?.appid).toBe(B);
    expect(lay.suspended).toBe(true);
    const ov = mergeOverview(steamOverview(), lay, 0)!;
    expect(ov.paused).toBe(true);
    expect(ov.update_network_bytes_per_second).toBe(0);
  });

  it("an item without a shortcut yet is left out", () => {
    const lay = layout(input(queue({ queued: [ours("nosc"), ours("3")] })));
    expect(lay.rows.map((r) => r.appid)).toEqual([C]);
  });

  it("a game reinstalling is not also listed as Completed", () => {
    const lay = layout(
      input(queue({ queued: [ours("2")], finished: [ours("2", { status: "complete" })] })),
    );
    expect(lay.rows.map((r) => r.kind)).toEqual(["queued"]);
  });

  it("no queue at all means no rows", () => {
    expect(layout(input(null)).rows).toEqual([]);
  });
});

describe("mergeItems", () => {
  it("keeps Steam's items, shifted, and appends ours", () => {
    const lay = layout(
      input(queue({ current: running, active: [running] }), {
        items: [
          steamItem(STEAM1, { queue_index: 0 }),
          steamItem(STEAM2, { queue_index: -1, deferred_time: 9 }),
        ],
        overview: steamOverview(),
      }),
    );
    const merged = mergeItems(
      [
        steamItem(STEAM1, { queue_index: 0 }),
        steamItem(STEAM2, { queue_index: -1, deferred_time: 9 }),
      ],
      lay,
    );
    expect(merged.map((i) => [i.appid, i.queue_index])).toEqual([
      [STEAM1, 1],
      [STEAM2, -1],
      [A, 0],
    ]);
  });

  it("never duplicates a row when Steam's payload already holds ours", () => {
    const lay = layout(input(queue({ queued: [ours("2")] })));
    const merged = mergeItems([steamItem(B, { queue_index: 0 })], lay);
    expect(merged.filter((i) => i.appid === B)).toHaveLength(1);
    expect(merged.find((i) => i.appid === B)?.buildid).toBe(0);
  });

  it("does not mutate Steam's items", () => {
    const native = [steamItem(STEAM1, { queue_index: 0 })];
    const lay = layout(
      input(queue({ current: running, active: [running] }), {
        items: native,
        overview: steamOverview(),
      }),
    );
    mergeItems(native, lay);
    expect(native[0].queue_index).toBe(0);
  });
});

describe("steamItemOf", () => {
  it("completed rows carry build 0 so Steam never saves them", () => {
    const lay = layout(
      input(
        queue({ finished: [ours("4", { status: "complete", end_time: 1234.7, total_bytes: GB })] }),
      ),
    );
    const row = steamItemOf(lay.rows[0], false);
    expect(row).toMatchObject({
      completed: true,
      buildid: 0,
      completed_time: 1234,
      queue_index: -1,
    });
    expect(row.update_type_info[0].progress[Stage.Download].bytes_total).toBe(GB);
    expect(row.update_type_info).toHaveLength(3);
  });

  it("the hero row is active; others are not", () => {
    const lay = layout(
      input(queue({ current: running, active: [running], queued: [ours("2")] }), {
        overview: steamOverview(),
      }),
    );
    expect(lay.rows.map((r) => steamItemOf(r, false).active)).toEqual([true, false]);
  });
});

describe("stagesOf", () => {
  it("downloading fills the Download stage with bytes and ETA", () => {
    const s = stagesOf(running);
    expect(s).toHaveLength(7);
    expect(s[Stage.Download]).toEqual({
      bytes_in_progress: 0.9 * GB,
      bytes_total: 2 * GB,
      estimated_time_remaining_sec: 55,
    });
  });

  it("verifying and extracting mark the download done and fill their stage", () => {
    const v = stagesOf({ ...running, download_phase: "verifying" });
    expect(v[Stage.Download].bytes_in_progress).toBe(2 * GB);
    expect(v[Stage.VerifyingStaged].bytes_in_progress).toBe(0.9 * GB);
    const x = stagesOf({ ...running, download_phase: "extracting" });
    expect(x[Stage.Copying].bytes_total).toBe(2 * GB);
  });

  it("prefix setup is a committing stage", () => {
    const p = stagesOf({ ...running, download_phase: "preparing" });
    expect(p[Stage.Committing].bytes_total).toBe(1);
  });

  it("unknown total stays zero rather than inventing sizes", () => {
    const s = stagesOf(ours("9", { status: "running", progress_percent: 30 }));
    expect(s[Stage.Download].bytes_total).toBe(0);
  });

  it("bytes past the total are clamped", () => {
    const s = stagesOf(ours("9", { status: "running", downloaded_bytes: 5, total_bytes: 3 }));
    expect(s[Stage.Download].bytes_in_progress).toBe(3);
  });
});

describe("mergeOverview", () => {
  it("is Steam's own while Steam has the hero", () => {
    const native = steamOverview({ update_appid: STEAM1 });
    const lay = layout(input(queue({ current: running, active: [running] }), { overview: native }));
    expect(mergeOverview(native, lay, 0)).toBe(native);
  });

  it("describes our hero in Steam's terms", () => {
    const native = steamOverview({ paused: true });
    const lay = layout(input(queue({ current: running, active: [running] }), { overview: native }));
    const ov = mergeOverview(native, lay, 50 * 1024 * 1024)!;
    expect(ov).toMatchObject({
      update_appid: A,
      paused: false,
      update_state: "Downloading",
      update_is_install: true,
      update_start_time: 1000,
      update_network_bytes_per_second: 20 * 1024 * 1024,
      update_peak_network_bytes_per_second: 50 * 1024 * 1024,
      update_disc_bytes_per_second: 22 * 1024 * 1024,
      overall_percent_complete: 45,
      overall_estimated_time_remaining_sec: 55,
      remote_client_id: "0",
    });
  });

  it("an update is not an install", () => {
    const upd = { ...running, is_update: true };
    const lay = layout(
      input(queue({ current: upd, active: [upd] }), { overview: steamOverview() }),
    );
    expect(mergeOverview(steamOverview(), lay, 0)!.update_is_install).toBe(false);
  });

  it("peak is never below the current rate", () => {
    const lay = layout(
      input(queue({ current: running, active: [running] }), { overview: steamOverview() }),
    );
    expect(mergeOverview(steamOverview(), lay, 0)!.update_peak_network_bytes_per_second).toBe(
      20 * 1024 * 1024,
    );
  });
});

describe("mergeHistory", () => {
  const sample = (t: number) => ({
    appid: A,
    rt_sample_time: t,
    network_bytes_per_second: t,
    disc_bytes_per_second: 0,
    is_upload: false,
  });

  it("is Steam's own without our hero", () => {
    const native = [sample(1)];
    expect(mergeHistory(native, layout(input(queue())), [sample(2)])).toBe(native);
  });

  it("pads to Steam's graph length and keeps the newest samples", () => {
    const native = Array.from({ length: 4 }, () => sample(0));
    const lay = layout(
      input(queue({ current: running, active: [running] }), { overview: steamOverview() }),
    );
    const h = mergeHistory(native, lay, [sample(1), sample(2), sample(3), sample(4), sample(5)])!;
    expect(h.map((s) => s.rt_sample_time)).toEqual([2, 3, 4, 5]);
    const short = mergeHistory(native, lay, [sample(9)])!;
    expect(short.map((s) => s.rt_sample_time)).toEqual([0, 0, 0, 9]);
  });
});

describe("update_state", () => {
  it("every phase maps to a state Steam's hero table knows (any other crashes the page)", () => {
    const phases = [
      "downloading",
      "starting",
      "verifying",
      "extracting",
      "preparing",
      "finalizing",
      "manual",
      "complete",
      "bogus",
      undefined,
    ];
    for (const phase of phases) {
      for (const paused of [false, true]) {
        const s = stateOf(ours("1", { status: "running", download_phase: phase as never }), paused);
        expect(STEAM_UPDATE_STATES).toContain(s);
      }
    }
  });

  it("paused reads Paused; setup reads Installing", () => {
    expect(stateOf(running, true)).toBe("Paused");
    expect(stateOf({ ...running, download_phase: "preparing" }, false)).toBe("Installing");
    expect(stateOf({ ...running, download_phase: "extracting" }, false)).toBe("Unpacking");
  });

  it("rates read 0 once bytes stop moving (backend keeps the last value)", () => {
    expect(ratesOf(running)).toEqual({ net: 20 * 1024 * 1024, disk: 22 * 1024 * 1024 });
    expect(ratesOf({ ...running, download_phase: "preparing" })).toEqual({ net: 0, disk: 0 });
    expect(ratesOf({ ...running, status: "queued" })).toEqual({ net: 0, disk: 0 });
  });

  it("the overview's state for a preparing hero is valid", () => {
    const prep = { ...running, download_phase: "preparing" as const };
    const lay = layout(
      input(queue({ current: prep, active: [prep] }), { overview: steamOverview() }),
    );
    const ov = mergeOverview(steamOverview(), lay, 0)!;
    expect(STEAM_UPDATE_STATES).toContain(ov.update_state);
    expect(ov.update_network_bytes_per_second).toBe(0);
  });
});

describe("hero against a paused Steam queue", () => {
  it("our running download takes the hero from Steam's paused one", () => {
    const lay = layout(
      input(queue({ current: running, active: [running] }), {
        items: [steamItem(STEAM1, { queue_index: 0, active: true })],
        overview: steamOverview({ update_appid: STEAM1, paused: true }),
      }),
    );
    expect(lay.hero?.appid).toBe(A);
    expect(
      mergeItems([steamItem(STEAM1, { queue_index: 0 })], lay).find((i) => i.appid === STEAM1)
        ?.queue_index,
    ).toBe(1);
  });

  it("our paused-all queue does not displace Steam's own queue head", () => {
    const lay = layout(
      input(queue({ queued: [ours("2")], suspended: true }), {
        items: [steamItem(STEAM1, { queue_index: 0 })],
        overview: steamOverview({ update_appid: STEAM1, paused: true }),
      }),
    );
    expect(lay.hero).toBeNull();
    expect(lay.rows[0]).toMatchObject({ appid: B, queueIndex: 1 });
  });
});

describe("bytes from a percentage", () => {
  it("a CLI that reports only a percentage still fills Steam's bars", () => {
    const epic = ours("1", {
      status: "running",
      progress_percent: 40,
      downloaded_bytes: 0,
      total_bytes: 1000,
    });
    expect(stagesOf(epic)[Stage.Download]).toMatchObject({
      bytes_in_progress: 400,
      bytes_total: 1000,
    });
  });

  it("reported bytes win over the percentage", () => {
    const gog = ours("1", {
      status: "running",
      progress_percent: 40,
      downloaded_bytes: 123,
      total_bytes: 1000,
    });
    expect(stagesOf(gog)[Stage.Download].bytes_in_progress).toBe(123);
  });
});

describe("installing files vs downloading data", () => {
  it("the install bar reads the measured disk share, the download bar the bytes", () => {
    const item = { ...running, progress_percent: 80, disk_percent: 35.7 };
    const lay = layout(
      input(queue({ current: item, active: [item] }), { overview: steamOverview() }),
    );
    const ov = mergeOverview(steamOverview(), lay, 0)!;
    expect(ov.overall_percent_complete).toBe(35);
    expect(ov.progress![Stage.Download].bytes_in_progress).toBe(0.9 * GB);
    expect(steamItemOf(lay.rows[0], false).update_type_info[0].overall_percent_complete).toBe(35);
  });

  it("without a disk measurement it falls back to the download share", () => {
    expect(installPercentOf({ ...running, disk_percent: null })).toBe(45);
    expect(installPercentOf({ ...running, disk_percent: undefined })).toBe(45);
    expect(installPercentOf({ ...running, disk_percent: 250 })).toBe(100);
  });
});
