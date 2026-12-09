/**
 * The restart button restarts Steam; it must not only stop it.
 *
 * It called `SteamClient.User.StartShutdown`. SteamOS's Gaming Mode session
 * starts Steam again after that, so it looked like a restart; a Flatpak Steam
 * (Anatase, issue #531) just stayed closed. `StartRestart` brings Steam back
 * by itself; shutdown stays as the fallback for a client without it.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@decky/ui", () => ({ ConfirmModal: () => null }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (k: string) => k }) }));

import { restartSteam } from "./SteamRestartModal";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("restartSteam", () => {
  it("asks Steam to restart, not to shut down", () => {
    const StartRestart = vi.fn();
    const StartShutdown = vi.fn();
    vi.stubGlobal("window", { SteamClient: { User: { StartRestart, StartShutdown } } });

    restartSteam();

    expect(StartRestart).toHaveBeenCalledWith(false);
    expect(StartShutdown).not.toHaveBeenCalled();
  });

  it("falls back to shutdown on a client without StartRestart", () => {
    const StartShutdown = vi.fn();
    vi.stubGlobal("window", { SteamClient: { User: { StartShutdown } } });

    restartSteam();

    expect(StartShutdown).toHaveBeenCalledWith(false);
  });

  it("does nothing outside Steam", () => {
    vi.stubGlobal("window", {});
    expect(() => restartSteam()).not.toThrow();
  });
});
