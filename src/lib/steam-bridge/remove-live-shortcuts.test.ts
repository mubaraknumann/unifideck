import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { removeLiveShortcuts } from "./remove-live-shortcuts";

const removeShortcut = vi.fn();
const live = new Map<number, unknown>();

beforeEach(() => {
  vi.useFakeTimers();
  removeShortcut.mockReset();
  live.clear();
  vi.stubGlobal("window", {
    SteamClient: { Apps: { RemoveShortcut: removeShortcut } },
    appStore: { m_mapApps: live },
  });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("removeLiveShortcuts", () => {
  it("passes Steam unsigned ids, once each", () => {
    removeLiveShortcuts([-100, 0x100000000 - 100, 3000000000]);
    expect(removeShortcut.mock.calls).toEqual([[4294967196], [3000000000]]);
  });

  it("retries only what Steam still shows", () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    live.set(3000000001, {});
    removeLiveShortcuts([3000000000, 3000000001]);
    removeShortcut.mockClear();
    vi.runAllTimers();
    expect(removeShortcut.mock.calls).toEqual([[3000000001]]);
  });
});
