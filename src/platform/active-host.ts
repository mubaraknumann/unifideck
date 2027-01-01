/**
 * The plugin's side of sharing a device with the Unifideck app.
 *
 * Only one of them may work on Steam's UI. The plugin has to know before its
 * first patch, without waiting for the backend, so the Unifideck app leaves a
 * mark in Steam's local storage (`unifideck_host/decky.py` writes the same
 * key). The backend has the final say: when it disagrees with the mark, the
 * mark is corrected and the plugin reloads.
 */
import { call } from "@decky/api";
import { rpcRoutes } from "../api/rpc-routes";
import { unwrapRpcEnvelope } from "../api/useRPC";
import { getDeckyBackend } from "../lib/plugin-update";

export const STANDALONE_ACTIVE_KEY = "unifideck:standalone-active";

export function standaloneIsActive(): boolean {
  try {
    return localStorage.getItem(STANDALONE_ACTIVE_KEY) === "1";
  } catch {
    return false;
  }
}

function markStandalone(active: boolean): void {
  if (active) localStorage.setItem(STANDALONE_ACTIVE_KEY, "1");
  else localStorage.removeItem(STANDALONE_ACTIVE_KEY);
}

/**
 * Decky keeps showing the panel that was open before a reload, which then
 * belongs to code that is gone. Back to its plugin list instead.
 */
function closeOpenPanel(): void {
  const { DeckyPluginLoader } = window as unknown as {
    DeckyPluginLoader?: { deckyState?: { closeActivePlugin?: () => void } };
  };
  DeckyPluginLoader?.deckyState?.closeActivePlugin?.();
}

/**
 * Take the Unifideck app's UI out of Steam, if it is still there. The Unifideck app
 * does this when it stops; this covers one that was killed.
 */
export function removeStandaloneUi(): void {
  (
    window as unknown as { __unifideckStandalone?: { dismount: () => void } }
  ).__unifideckStandalone?.dismount();
}

async function reloadPlugin(): Promise<void> {
  closeOpenPanel();
  await getDeckyBackend()?.call("loader/reload_plugin", "Unifideck");
}

/** Reload when the backend's state is not what the mark says. */
export async function checkSteppedAside(): Promise<void> {
  const route = rpcRoutes.getHostState;
  try {
    const { active } = unwrapRpcEnvelope<{ active: boolean }>(
      await call<[], unknown>(route),
      { route },
    );
    if (active !== standaloneIsActive()) return;
    markStandalone(!active);
    await reloadPlugin();
  } catch (e) {
    console.warn("[Unifideck] could not check which Unifideck is active:", e);
  }
}

/** Stop the Unifideck app and let the plugin work again. */
export async function switchToPlugin(): Promise<void> {
  const route = rpcRoutes.switchToPlugin;
  unwrapRpcEnvelope(await call<[], unknown>(route), { route });
  markStandalone(false);
  await reloadPlugin();
}
