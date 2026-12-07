// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";

// The fallback window lives on Steam's own store (what `@decky/ui`'s
// `Router` is): window.SteamUIStore.WindowStore.GamepadUIMainWindowInstance.
let routerMock: { WindowStore?: unknown } = {};
function setStore(store: Record<string, unknown>): void {
  (window as unknown as { SteamUIStore?: unknown }).SteamUIStore = {
    ...store,
    get WindowStore() {
      return routerMock.WindowStore;
    },
  };
}

import { navigateToApp } from "./navigate-to-app";

describe("navigateToApp", () => {
  const originalSteamUIStore = (window as unknown as { SteamUIStore?: unknown }).SteamUIStore;

  beforeEach(() => {
    routerMock = {};
  });

  afterEach(() => {
    (window as unknown as { SteamUIStore?: unknown }).SteamUIStore = originalSteamUIStore;
  });

  it("calls Navigator.App on the focused window instance", () => {
    const App = vi.fn();
    setStore({
      GetFocusedWindowInstance: () => ({ Navigator: { App } }),
    });

    navigateToApp(12345);

    expect(App).toHaveBeenCalledWith(12345);
  });

  it("falls back to the Gamepad UI main window when nothing is focused", () => {
    const App = vi.fn();
    setStore({
      GetFocusedWindowInstance: () => undefined,
    });
    routerMock = {
      WindowStore: { GamepadUIMainWindowInstance: { Navigator: { App } } },
    };

    navigateToApp(999);

    expect(App).toHaveBeenCalledWith(999);
  });

  it("falls back when GetFocusedWindowInstance throws", () => {
    const App = vi.fn();
    setStore({
      GetFocusedWindowInstance: () => {
        throw new Error("boom");
      },
    });
    routerMock = {
      WindowStore: { GamepadUIMainWindowInstance: { Navigator: { App } } },
    };

    navigateToApp(1);

    expect(App).toHaveBeenCalledWith(1);
  });

  it("converts a signed sibling appid to unsigned before calling Navigator.App", () => {
    // appStore.m_mapApps (what Navigator.App resolves against) is keyed by
    // the UNSIGNED form on a live device — confirmed by dumping its keys.
    // GroupSibling.appId, read live off an actually-rendered switcher via
    // a React-fiber walk, turned out to be SIGNED (-584483551 for a real
    // shortcut whose unsigned form is 3710483745) — this is what silently
    // broke every click.
    const App = vi.fn();
    setStore({
      GetFocusedWindowInstance: () => ({ Navigator: { App } }),
    });

    navigateToApp(-584483551);

    expect(App).toHaveBeenCalledWith(3710483745);
  });

  it("passes a small real Steam appid through unchanged (sign-invariant range)", () => {
    const App = vi.fn();
    setStore({
      GetFocusedWindowInstance: () => ({ Navigator: { App } }),
    });

    navigateToApp(632470); // Disco Elysium's real Steam appid

    expect(App).toHaveBeenCalledWith(632470);
  });

  it("does not throw when no window with a Navigator can be found", () => {
    setStore({
      GetFocusedWindowInstance: () => undefined,
    });
    routerMock = {};

    expect(() => navigateToApp(1)).not.toThrow();
  });

  it("replaces the current page when asked, with the unsigned route", () => {
    const App = vi.fn();
    const Navigate = vi.fn();
    setStore({
      GetFocusedWindowInstance: () => ({ Navigator: { App }, Navigate }),
    });

    navigateToApp(-1222327091, { replace: true });

    expect(Navigate).toHaveBeenCalledWith("/library/app/3072640205", true);
    expect(App).not.toHaveBeenCalled();
  });

  it("falls back to Navigator.App when the window has no Navigate", () => {
    const App = vi.fn();
    setStore({
      GetFocusedWindowInstance: () => ({ Navigator: { App } }),
    });

    navigateToApp(409710, { replace: true });

    expect(App).toHaveBeenCalledWith(409710);
  });
});
