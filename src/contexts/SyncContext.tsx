/**
 * SyncContext — React wrapper around the boot-time SyncStore.
 *
 * The heavy lifting (EventBus subscriptions, progress polling,
 * Steam-restart modal) now lives in `stores/sync-store.tsx` and
 * runs independently of QAM mount.
 *
 * This context provides:
 *   - Reactive `progress`, `isSyncing`, `isCancelling` via
 *     `useSyncExternalStore`
 *   - User-initiated actions: `startSync` / `forceSync` (Library Sync,
 *     every store), `syncGames` / `syncImages` (a store row; a list of
 *     store ids, or nothing for every store), and `cancelSync`.
 */
import {
  createContext,
  FC,
  ReactNode,
  useCallback,
  useContext,
  useSyncExternalStore,
} from "react";
import { useRPCMutation } from "../api/useRPC";
import { rpcRoutes } from "../api/rpc-routes";
import { syncStore } from "../stores/sync-store";
import { prepareForSync } from "../lib/steam-bridge/prepare-sync";
import { linkXboxPc } from "../services/store/xbox-pc-link";
import type { StoreId } from "../types/api";
import type { QueuedSyncResult, SyncProgress } from "../types/syncProgress";

/** Sync context value. */
interface SyncContextValue {
  progress: SyncProgress | null;
  isSyncing: boolean;
  isCancelling: boolean;
  /** Stores that failed in the current or last run (SyncSnapshot). */
  failedStores: string[];
  /** Sync every store, using each store's library cache (Library Sync). */
  startSync: () => Promise<void>;
  /** Sync every store, bypassing the caches (Library Sync → Force Sync). */
  forceSync: (resyncArtwork?: boolean) => Promise<void>;
  /** Re-fetch these stores' libraries (all stores when omitted). */
  syncGames: (stores?: StoreId[]) => Promise<void>;
  /**
   * Download these stores' artwork (all stores when omitted): only what is
   * missing, or with `replace` every image again, overwriting what is there.
   */
  syncImages: (
    stores?: StoreId[],
    options?: { replace?: boolean },
  ) => Promise<void>;
  cancelSync: () => Promise<void>;
}

const Ctx = createContext<SyncContextValue | null>(null);

/**
 * Provider that exposes sync state and actions. State comes from
 * the boot-time `syncStore` singleton; actions are thin wrappers
 * around RPC mutations that also notify the store.
 */
export const SyncProvider: FC<{ children: ReactNode }> = ({ children }) => {
  const { progress, isSyncing, isCancelling, failedStores } =
    useSyncExternalStore(syncStore.subscribe, syncStore.getSnapshot);

  // Every sync RPC queues its request and returns at once; progress
  // arrives through bus events and the `get_sync_progress` poll.
  const startMut = useRPCMutation<[], QueuedSyncResult>(
    rpcRoutes.syncLibraries,
  );

  const forceMut = useRPCMutation<[boolean?], QueuedSyncResult>(
    rpcRoutes.forceSyncLibraries,
  );

  const gamesMut = useRPCMutation<[StoreId[] | null], QueuedSyncResult>(
    rpcRoutes.syncStoreLibraries,
  );

  const imagesMut = useRPCMutation<
    [StoreId[] | null, boolean],
    QueuedSyncResult
  >(rpcRoutes.resyncStoreArtwork);

  const cancelMut = useRPCMutation<[], { ok: boolean }>(rpcRoutes.cancelSync);

  const startSync = useCallback(async () => {
    if (isSyncing) return;
    // A signed-out Xbox PC has no other way back to the sign-in. It resyncs by
    // itself when it ends, and that sync queues behind this one.
    void linkXboxPc({ auto: true });
    // Confirm the live active Steam user + refresh the owned-library snapshot
    // before the backend fetch, so shortcuts land in the right userdata dir
    // and Steam-linked Ubisoft games are hidden this run. Shared with the
    // post-login sync, which used to skip all of it.
    await prepareForSync();
    void startMut
      .mutate()
      .catch((e) => console.warn("[SyncContext] startSync RPC failed", e));
  }, [isSyncing, startMut]);

  const forceSync = useCallback(
    async (resyncArtwork?: boolean) => {
      void linkXboxPc({ auto: true });
      await prepareForSync();
      void forceMut
        .mutate(resyncArtwork)
        .catch((e) => console.warn("[SyncContext] forceSync RPC failed", e));
    },
    [forceMut],
  );

  // No `isSyncing` guard on either action: the backend queues a request
  // behind the running sync, which is what lets a second store row be
  // pressed mid-sync and show as queued.
  const syncGames = useCallback(
    async (stores?: StoreId[]) => {
      // A signed-out Xbox PC has no other way back to the sign-in. It resyncs
      // by itself when it ends, and that sync queues behind this one.
      void linkXboxPc({ auto: true });
      // Confirm the live active Steam user + refresh the owned-library
      // snapshot before the backend fetch, so shortcuts land in the right
      // userdata dir and Steam-linked Ubisoft games are hidden this run.
      // Shared with the post-login sync, which used to skip all of it.
      await prepareForSync();
      void gamesMut
        .mutate(stores ?? null)
        .catch((e) => console.warn("[SyncContext] syncGames RPC failed", e));
      void syncStore.refresh();
    },
    [gamesMut],
  );

  const syncImages = useCallback(
    async (stores?: StoreId[], options?: { replace?: boolean }) => {
      // No library fetch, but the run still ends in a shortcut reconcile
      // that writes shortcuts.vdf, so it needs the same active-user check.
      await prepareForSync();
      void imagesMut
        .mutate(stores ?? null, Boolean(options?.replace))
        .catch((e) => console.warn("[SyncContext] syncImages RPC failed", e));
      void syncStore.refresh();
    },
    [imagesMut],
  );

  const cancelSync = useCallback(async () => {
    if (!isSyncing || isCancelling) return;
    syncStore.notifyCancelRequested();
    await cancelMut.mutate();
  }, [isSyncing, isCancelling, cancelMut]);

  const value: SyncContextValue = {
    progress,
    isSyncing,
    isCancelling,
    failedStores,
    startSync,
    forceSync,
    syncGames,
    syncImages,
    cancelSync,
  };

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
};

/**
 * Access the SyncContext value. Throws if used
 * outside `<SyncProvider>` — a tree-wiring bug.
 *
 * @throws Error when the provider is missing.
 */
export function useSync(): SyncContextValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSync called outside <SyncProvider>");

  return v;
}
