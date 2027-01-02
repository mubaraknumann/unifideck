/**
 * "Remove all Unifideck data": the backend's wipe, then what only the
 * running Steam can forget (shortcuts in memory, our collections).
 *
 * Used by the Cleanup button, by uninstalling the Unifideck app from its
 * settings, and by the app's own uninstall command.
 */
import { call } from "@decky/api";
import { rpcRoutes } from "../api/rpc-routes";
import { unwrapRpcEnvelope } from "../api/useRPC";
import { deleteAllUnifideckCollections } from "../lib/steam-bridge/collection-manager";
import { removeLiveShortcuts } from "../lib/steam-bridge/remove-live-shortcuts";

export interface CleanupChoice {
  deleteGames: boolean;
  deleteSaves: boolean;
}

export interface CleanupResult {
  deleted_games: number;
  deleted_artwork_count: number;
  logged_out_count: number;
  deleted_stray_files_count: number;
  deleted_residual_count: number;
  deleted_app_ids?: number[];
  /** Game folders that are still on disk. */
  failed_folders?: string[];
}

/** Throws when the backend refused or failed. */
export async function runFullCleanup(
  choice: CleanupChoice,
): Promise<CleanupResult> {
  const route = rpcRoutes.performFullCleanup;
  const result = unwrapRpcEnvelope<CleanupResult>(
    await call<[boolean, boolean], unknown>(
      route,
      choice.deleteGames,
      choice.deleteSaves,
    ),
    { route },
  );
  if (result.deleted_app_ids?.length) {
    removeLiveShortcuts(result.deleted_app_ids);
  }
  await deleteAllUnifideckCollections().catch((e) =>
    console.error("[Cleanup] delete collections failed", e),
  );
  // Tell the frontend its library is gone. Two mechanisms, two scopes:
  // the backend emits SHORTCUT_INSTALL_STATE_CHANGED per cleared game
  // (Downloads tab + per-app install flags), while this window event is
  // the existing "re-read the whole library" hook: LibraryContext,
  // library-filters and overview-enrichment all listen, so store tabs and
  // counts drop to zero without a reload. Safe after the collection delete:
  // an empty library makes `syncTab` delete leftover `[Unifideck]`
  // collections, never create them.
  window.dispatchEvent(new CustomEvent("unifideck-sync-completed"));
  return result;
}
