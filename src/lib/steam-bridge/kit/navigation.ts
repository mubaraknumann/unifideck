/**
 * Steam's UI store and router, read from Steam's own global.
 *
 * `@decky/ui`'s `Router` is `window.SteamUIStore`, and its `Navigation`
 * calls the focused window instance: `Navigate(path)` sits on the window,
 * its `Navigator` holds named routes (verified live 2026-12-02).
 * Reading them here keeps the plugin independent of the running Decky's
 * library.
 */

export interface SteamWindowInstance {
  /** Go to a route path (`"/library/home"`); `replace` swaps the page. */
  Navigate?: (path: string, replace?: boolean) => void;
  /** Named routes: `App(appId)`, `Downloads()`, `Home()`, … */
  Navigator?: {
    App?: (appId: number) => void;
  } & Record<string, unknown>;
  [key: string]: unknown;
}

export interface SteamUIStore {
  GetFocusedWindowInstance?: () => SteamWindowInstance | null | undefined;
  MainRunningApp?: unknown;
  WindowStore?: {
    GamepadUIMainWindowInstance?: SteamWindowInstance;
  };
  [key: string]: unknown;
}

/** `window.SteamUIStore`, or null before Steam has made it. */
export function steamUIStore(): SteamUIStore | null {
  return (
    (window as unknown as { SteamUIStore?: SteamUIStore }).SteamUIStore ?? null
  );
}

/** The Big Picture main window, or null outside Gaming Mode. */
export function gamepadMainWindow(): SteamWindowInstance | null {
  return steamUIStore()?.WindowStore?.GamepadUIMainWindowInstance ?? null;
}

/** The focused Steam window, falling back to the Big Picture main one. */
export function focusedWindow(): SteamWindowInstance | null {
  let win: SteamWindowInstance | null | undefined;
  try {
    win = steamUIStore()?.GetFocusedWindowInstance?.();
  } catch {
    win = null;
  }
  return win ?? gamepadMainWindow();
}

/** Navigate the focused Steam window to `path` (e.g. "/library/home").
 *  False when there is no window to navigate. */
export function navigate(path: string): boolean {
  const win = focusedWindow();
  if (typeof win?.Navigate !== "function") return false;
  win.Navigate(path);
  return true;
}

/** True while a game runs (Steam's own "main running app"). */
export function isAppRunning(): boolean {
  return steamUIStore()?.MainRunningApp != null;
}
