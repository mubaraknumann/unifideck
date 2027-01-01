/**
 * Tell the backend which shortcuts Steam has loaded.
 *
 * Steam erases what a sync added if any shortcut changes before it restarts,
 * so the backend keeps putting those rows back until they show up here
 * (`services/shortcut/live_check.py`).
 */
import { call } from "@decky/api";
import { rpcRoutes } from "../../api/rpc-routes";
import { unwrapRpcEnvelope } from "../../api/useRPC";

const SHORTCUT_APP_TYPE = 1073741824;
const POLL_MS = 1000;
/** Unchanged polls before the list counts as complete. Our page code can run
 *  before Steam has loaded its shortcuts. */
const STABLE_POLLS = 5;
const MAX_POLLS = 120;

interface LiveCheck {
  waiting: number;
  restored: number;
  prompt_restart: boolean;
}

interface AppMapWindow {
  appStore?: {
    m_mapApps?: {
      forEach?: (cb: (app: { app_type?: number }, id: number) => void) => void;
    };
  };
}

/** Appids of every non-Steam shortcut, or null before Steam has any app. */
function readShortcutIds(): number[] | null {
  const map = (window as unknown as AppMapWindow).appStore?.m_mapApps;
  if (!map?.forEach) return null;
  const ids: number[] = [];
  let apps = 0;
  map.forEach((app, id) => {
    apps += 1;
    if (app?.app_type === SHORTCUT_APP_TYPE) ids.push(id);
  });
  return apps > 0 ? ids : null;
}

/** Wait until Steam's shortcut list stops growing. Null if it never loads. */
export async function waitForShortcutIds(): Promise<number[] | null> {
  let count = -1;
  let stable = 0;
  for (let i = 0; i < MAX_POLLS; i++) {
    const ids = readShortcutIds();
    stable = ids !== null && ids.length === count ? stable + 1 : 0;
    if (ids !== null && stable >= STABLE_POLLS) return ids;
    count = ids?.length ?? -1;
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  return null;
}

/** Report Steam's shortcuts. True when a restart would bring games back. */
export async function confirmLiveShortcuts(): Promise<boolean> {
  try {
    const ids = await waitForShortcutIds();
    if (ids === null) {
      console.error(
        "[Unifideck] Steam's app list never loaded; " +
          "missing games cannot be checked until Steam restarts",
      );
      return false;
    }
    const raw = await call<[number[]], unknown>(
      rpcRoutes.confirmLiveShortcuts,
      ids,
    );
    const result = unwrapRpcEnvelope<LiveCheck | null>(raw, {
      route: rpcRoutes.confirmLiveShortcuts,
      throwing: false,
    });
    return result?.prompt_restart === true;
  } catch (e) {
    console.error("[Unifideck] confirmLiveShortcuts failed:", e);
    return false;
  }
}
