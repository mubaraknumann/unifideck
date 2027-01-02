import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.hoisted(() => vi.fn());
const running = vi.hoisted(() => vi.fn(() => false));
const showToast = vi.hoisted(() => vi.fn());
vi.mock("./host", () => ({ post }));
vi.mock("../lib/steam-bridge/kit", () => ({ isAppRunning: running }));
vi.mock("../services/show-toast", () => ({ showToast }));
vi.mock("../services/toast-text", () => ({
  headerText: (key: string) => key,
  toastText: (key: string) => key,
}));

import { installRelease, reportLastInstall, watchInstall } from "./installer";
import type { InstallRequest } from "../platform/installer-types";

const request = {
  release: { version: "0.9.1", size_bytes: 100 },
} as unknown as InstallRequest;

const listener = () => ({
  onStart: vi.fn(),
  onProgress: vi.fn(),
  onFinish: vi.fn(),
  onGone: vi.fn(),
  onFail: vi.fn(),
});

/** The host's answers to `update_status`, one per question. */
function host(...answers: unknown[]) {
  post.mockImplementation((_path: string, { method }: { method: string }) =>
    Promise.resolve(
      method === "update"
        ? ""
        : method === "update_status"
        ? answers.length > 1
          ? answers.shift()
          : answers[0]
        : undefined,
    ),
  );
}
const status = (state: string, reason = "", percent = 0) => ({
  state,
  reason,
  percent,
});
const asked = (method: string) => post.mock.calls.filter(([, body]) => body.method === method);

describe("installing a version of the app", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    vi.spyOn(console, "error").mockImplementation(() => undefined);
  });
  afterEach(() => vi.useRealTimers());

  it("does not start while a game runs", async () => {
    running.mockReturnValueOnce(true);
    expect(await installRelease(request)).toBe("gameRunning");
    expect(post).not.toHaveBeenCalled();
  });

  it("shows the download, then why it failed", async () => {
    host(status("downloading", "", 40), status("failed", "No space."));
    const watcher = listener();
    const stop = watchInstall(watcher);
    await vi.advanceTimersByTimeAsync(3000);
    expect(watcher.onStart).not.toHaveBeenCalled();
    expect(await installRelease(request)).toBe("");
    expect(asked("update")[0][1].args).toEqual({ version: "0.9.1" });
    expect(watcher.onStart).toHaveBeenCalledOnce();
    await vi.advanceTimersByTimeAsync(1000);
    expect(watcher.onProgress).toHaveBeenCalledWith(40, "download_zip");
    expect(asked("update_status")[0][1].args).toEqual({ size: 100 });
    await vi.advanceTimersByTimeAsync(1000);
    expect(watcher.onFail).toHaveBeenCalledWith("failed", "No space.");
    expect(asked("update_seen")).toHaveLength(1);
    stop();
  });

  it("says so when it fails after the window was closed", async () => {
    host(status("downloading"), status("failed", "No space."));
    watchInstall(listener())();
    await installRelease(request);
    await vi.advanceTimersByTimeAsync(3000);
    expect(showToast).toHaveBeenCalledOnce();
    expect(asked("update_seen")).toHaveLength(1);
  });

  it("does not call the switch from the plugin an update", async () => {
    host({ ...status("done"), switch: true });
    reportLastInstall();
    await vi.advanceTimersByTimeAsync(1000);
    expect(showToast).not.toHaveBeenCalled();
    expect(asked("update_seen")).toHaveLength(1);
  });

  it("closes what this UI shows when it is replaced", () => {
    host(status("none"));
    const watcher = listener();
    watchInstall(watcher);
    reportLastInstall()();
    expect(watcher.onGone).toHaveBeenCalledOnce();
  });

  it.each([
    ["done", "toasts.updater.installed"],
    ["failed", "toasts.updater.installFailed"],
  ])("the next UI says once that it is %s", async (state, body) => {
    host(status("installing"), status(state));
    reportLastInstall();
    await vi.advanceTimersByTimeAsync(5000);
    expect(showToast).toHaveBeenCalledOnce();
    expect(showToast.mock.calls[0][0].body).toBe(body);
    expect(asked("update_seen")).toHaveLength(1);
  });

  it("says nothing after an ordinary start", async () => {
    host(status("none"));
    reportLastInstall();
    await vi.advanceTimersByTimeAsync(5000);
    expect(showToast).not.toHaveBeenCalled();
    expect(asked("update_status")).toHaveLength(1);
  });
});
