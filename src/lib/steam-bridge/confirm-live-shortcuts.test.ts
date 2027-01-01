import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const call = vi.hoisted(() => vi.fn());
vi.mock("@decky/api", () => ({ call }));

import { confirmLiveShortcuts } from "./confirm-live-shortcuts";

const SHORTCUT = { app_type: 1073741824 };
const GAME = { app_type: 1 };
const apps = new Map<number, { app_type: number }>();
const reply = (prompt_restart: boolean) => ({
  success: true,
  error: null,
  data: { waiting: 0, restored: 0, prompt_restart },
});

beforeEach(() => {
  vi.useFakeTimers();
  call.mockReset().mockResolvedValue(reply(false));
  apps.clear();
  vi.stubGlobal("window", { appStore: { m_mapApps: apps } });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("confirmLiveShortcuts", () => {
  it("sends only shortcuts, once the list has stopped growing", async () => {
    apps.set(10, GAME).set(3000000001, SHORTCUT);
    const done = confirmLiveShortcuts();
    await vi.advanceTimersByTimeAsync(3000);
    apps.set(3000000002, SHORTCUT);
    await vi.advanceTimersByTimeAsync(4000);
    expect(call).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(4000);
    await done;
    expect(call).toHaveBeenCalledTimes(1);
    expect(call).toHaveBeenCalledWith("confirm_live_shortcuts", [3000000001, 3000000002]);
  });

  it("sends nothing when Steam never loads its apps", async () => {
    const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
    const done = confirmLiveShortcuts();
    await vi.advanceTimersByTimeAsync(130_000);
    expect(await done).toBe(false);
    expect(call).not.toHaveBeenCalled();
    quiet.mockRestore();
  });

  it("asks for a restart only when the backend does", async () => {
    apps.set(10, GAME);
    call.mockResolvedValue(reply(true));
    const done = confirmLiveShortcuts();
    await vi.advanceTimersByTimeAsync(7000);
    expect(await done).toBe(true);
  });
});
