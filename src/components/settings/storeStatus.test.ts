/**
 * The status a store row shows — the one place its rules live.
 *
 * `t` here echoes the key plus its interpolation values, so assertions
 * pin both which string was chosen and what was fed into it.
 */
import { describe, it, expect } from "vitest";
import type { TFunction } from "i18next";
import { formatStoreStatus, isQueued, type StoreStatusInput } from "./storeStatus";
import type { StoreSyncRow } from "../../types/syncProgress";

const t = ((key: string, values?: Record<string, unknown>) =>
  values ? `${key}${JSON.stringify(values)}` : key) as unknown as TFunction;

const BLANK = { text: "", tone: "normal" };
const QUEUED = { text: "storeConnections.queued", tone: "normal", queued: true };

function input(over: Partial<StoreStatusInput> = {}): StoreStatusInput {
  return {
    connected: true,
    queued: false,
    recentlyFinished: false,
    ...over,
  };
}

function row(over: Partial<StoreSyncRow>): StoreSyncRow {
  return {
    state: "active",
    phase: "games",
    done: 0,
    total: 0,
    error: null,
    ...over,
  };
}

describe("formatStoreStatus", () => {
  it("leaves a signed-out store blank, whatever else applies", () => {
    const line = formatStoreStatus(
      t,
      input({ connected: false, row: row({ state: "error" }), queued: true }),
    );
    expect(line).toEqual(BLANK);
  });

  it("counts games while the library is fetched", () => {
    const line = formatStoreStatus(
      t,
      input({ row: row({ phase: "games", done: 41, total: 120 }) }),
    );
    expect(line.text).toBe('storeConnections.progressGames{"done":41,"count":120}');
    expect(line.detail).toBeUndefined();
    expect(line.queued).toBeUndefined();
  });

  it("counts images while artwork downloads", () => {
    const line = formatStoreStatus(
      t,
      input({ row: row({ phase: "artwork", done: 210, total: 340 }) }),
    );
    expect(line.text).toBe('storeConnections.progressImages{"done":210,"count":340}');
  });

  it("counts games for the metadata and compat steps too", () => {
    const line = formatStoreStatus(t, input({ row: row({ phase: "compat", done: 0, total: 0 }) }));
    expect(line.text).toBe('storeConnections.progressGames{"done":0,"count":0}');
  });

  it("marks an active store that has not started as queued, not 0/N", () => {
    const line = formatStoreStatus(
      t,
      input({ row: row({ phase: "artwork", done: 0, total: 459 }) }),
    );
    expect(line).toEqual(QUEUED);
    const started = formatStoreStatus(
      t,
      input({ row: row({ phase: "artwork", done: 1, total: 459 }) }),
    );
    expect(started.text).toBe('storeConnections.progressImages{"done":1,"count":459}');
  });

  it("marks a queued row as queued", () => {
    expect(formatStoreStatus(t, input({ row: row({ state: "queued" }) }))).toEqual(QUEUED);
  });

  it("is blank for a row that finished its part of the run", () => {
    expect(formatStoreStatus(t, input({ row: row({ state: "waiting" }) }))).toEqual(BLANK);
  });

  it("keeps a failure red with its message as detail", () => {
    const line = formatStoreStatus(t, input({ row: row({ state: "error", error: "timeout" }) }));
    expect(line).toEqual({
      text: "storeConnections.failed",
      tone: "error",
      detail: "timeout",
    });
  });

  it("shows Done only right after the run finishes", () => {
    const done = row({ state: "done" });
    expect(formatStoreStatus(t, input({ row: done, recentlyFinished: true })).text).toBe(
      "storeConnections.done",
    );
    expect(formatStoreStatus(t, input({ row: done }))).toEqual(BLANK);
  });

  it("shows Cancelled only right after the run is cancelled", () => {
    const cancelled = row({ state: "cancelled" });
    expect(formatStoreStatus(t, input({ row: cancelled, recentlyFinished: true })).text).toBe(
      "storeConnections.cancelled",
    );
  });

  it("marks a store that a queued request names", () => {
    expect(formatStoreStatus(t, input({ queued: true }))).toEqual(QUEUED);
  });

  it("shows no game count when idle", () => {
    expect(formatStoreStatus(t, input())).toEqual(BLANK);
  });
});

describe("isQueued", () => {
  it("matches a named store or an all-stores request", () => {
    expect(isQueued(null, "epic")).toBe(false);
    expect(isQueued({ kind: "force", stores: ["gog"] }, "epic")).toBe(false);
    expect(isQueued({ kind: "force", stores: ["epic"] }, "epic")).toBe(true);
    expect(isQueued({ kind: "sync", stores: null }, "epic")).toBe(true);
  });
});
