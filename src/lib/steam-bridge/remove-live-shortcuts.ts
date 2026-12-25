/**
 * Remove shortcuts from the running Steam client.
 *
 * Steam keeps its shortcuts in memory: deleting them from `shortcuts.vdf`
 * alone leaves the tiles up until a restart, and Steam may write them back.
 */

const CHECK_DELAY_MS = 3000;

interface AppMapWindow {
  appStore?: { m_mapApps?: { get?: (id: number) => unknown } };
}

/** `shortcuts.vdf` stores signed ids; Steam's app map uses unsigned ones. */
export function toUnsignedAppId(id: number): number {
  return id < 0 ? id + 0x100000000 : id;
}

function isLive(appId: number): boolean {
  const map = (window as unknown as AppMapWindow).appStore?.m_mapApps;
  return map?.get?.(appId) != null;
}

function removeAll(appIds: number[]): void {
  const apps = window.SteamClient?.Apps;
  if (!apps?.RemoveShortcut) {
    console.error(
      "[Unifideck] SteamClient.Apps.RemoveShortcut is missing; " +
        "removed games stay visible until Steam restarts",
    );
    return;
  }
  for (const appId of appIds) {
    try {
      apps.RemoveShortcut(appId);
    } catch (e) {
      console.error(`[Unifideck] RemoveShortcut(${appId}) failed:`, e);
    }
  }
}

/** Remove `appIds` (signed or unsigned), then retry once what Steam kept. */
export function removeLiveShortcuts(appIds: number[]): void {
  const ids = [...new Set(appIds.map(toUnsignedAppId))];
  if (ids.length === 0) return;
  removeAll(ids);
  setTimeout(() => {
    const left = ids.filter(isLive);
    if (left.length === 0) return;
    console.warn("[Unifideck] Steam still shows removed shortcuts:", left);
    removeAll(left);
  }, CHECK_DELAY_MS);
}
