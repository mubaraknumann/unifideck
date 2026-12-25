/**
 * Signing out of a store, and the clean-up that follows every sync.
 *
 * The backend deletes the store's shortcuts, library entries and cached data
 * (`services/store_sign_out.py`) and returns the shortcut ids; this side
 * removes them from the running Steam client. Steam can write a removed
 * shortcut back, so each sync asks the backend for anything left of a store
 * the user signed out of. A store that is only unreachable is never touched.
 */
import { call } from "@decky/api";
import { rpcRoutes } from "../../api/rpc-routes";
import { unwrapRpcEnvelope } from "../../api/useRPC";
import { removeLiveShortcuts } from "../../lib/steam-bridge/remove-live-shortcuts";
import type { StoreId } from "../../types/api";

const SYNC_COMPLETED = "unifideck-sync-completed";

/** What the sign-out dialog needs to know. */
export interface SignOutInfo {
  installed_titles: string[];
  /** Uninstalling this store's games always deletes their Proton files. */
  prefix_always_deleted: boolean;
  unuploaded_saves: number;
}

/** The user's answer in the sign-out dialog. */
export interface SignOutChoice {
  uninstall: boolean;
  deletePrefixes: boolean;
}

interface SignOutResult {
  removed_app_ids: number[];
  uninstalled: number;
  /** Titles whose files are still on disk. */
  failed: string[];
}

export async function getSignOutInfo(store: StoreId): Promise<SignOutInfo> {
  const route = rpcRoutes.getStoreSignOutInfo;
  return unwrapRpcEnvelope<SignOutInfo>(
    await call<[StoreId], unknown>(route, store),
    { route },
  );
}

/** Sign out and remove the store from Steam. Throws when it was refused. */
export async function signOutStore(
  store: StoreId,
  choice: SignOutChoice,
): Promise<SignOutResult> {
  const route = rpcRoutes.signOutStore;
  const result = unwrapRpcEnvelope<SignOutResult>(
    await call<[StoreId, boolean, boolean], unknown>(
      route,
      store,
      choice.uninstall,
      choice.deletePrefixes,
    ),
    { route },
  );
  removeLiveShortcuts(result.removed_app_ids);
  // The existing "re-read the whole library" hook: tabs, counts, collections.
  window.dispatchEvent(new CustomEvent(SYNC_COMPLETED));
  return result;
}

async function cleanUp(): Promise<void> {
  const route = rpcRoutes.cleanUpSignedOutStores;
  try {
    const result = unwrapRpcEnvelope<{ removed_app_ids: number[] }>(
      await call<[], unknown>(route),
      { route },
    );
    removeLiveShortcuts(result.removed_app_ids);
  } catch (e) {
    console.error("[Unifideck] signed-out store clean-up failed:", e);
  }
}

/** Clean up after every sync. Returns the disposer. */
export function startSignedOutCleanup(): () => void {
  const onSync = (): void => void cleanUp();
  window.addEventListener(SYNC_COMPLETED, onSync);
  return () => window.removeEventListener(SYNC_COMPLETED, onSync);
}
