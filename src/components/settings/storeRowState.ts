/**
 * useStoreRowState — one store's sync state, as its row and its options
 * modal both show it.
 *
 * Reads the boot-time `syncStore` singleton directly instead of
 * `SyncContext`, because the options modal renders outside the plugin's
 * React providers. That is what keeps the modal live: its status line,
 * its game count and whether its sync buttons are enabled follow the run
 * while it is open, instead of freezing at the moment it opened.
 */
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";
import { useSyncCooldown } from "../../hooks/useSyncCooldown";
import { syncStore } from "../../stores/sync-store";
import type { StoreId } from "../../types/api";
import type { StoreSyncState } from "../../types/syncProgress";
import {
  type StoreStatusLine,
  formatStoreStatus,
  isQueued,
} from "./storeStatus";

/** How long "Done" / "Cancelled" shows before the row goes back to blank. */
const FINISHED_VISIBLE_MS = 4000;

/** States in which a store is part of the run still in progress. */
const IN_RUN_STATES: readonly StoreSyncState[] = [
  "queued",
  "active",
  "waiting",
];

/**
 * True for a few seconds after `state` turns `done` / `cancelled`.
 *
 * Only a transition counts: a row that was already finished when the QAM
 * opened stays blank, not a stale "Done".
 */
function useRecentlyFinished(state: StoreSyncState | undefined): boolean {
  const [recent, setRecent] = useState(false);
  const previous = useRef(state);
  useEffect(() => {
    const was = previous.current;
    previous.current = state;
    if (state !== "done" && state !== "cancelled") {
      setRecent(false);
      return undefined;
    }
    if (was === state) return undefined;
    setRecent(true);
    const id = window.setTimeout(() => setRecent(false), FINISHED_VISIBLE_MS);
    return () => window.clearTimeout(id);
  }, [state]);
  return recent;
}

export interface StoreRowState {
  /** The status slot / status line. */
  line: StoreStatusLine;
  /** Whether this store's sync buttons are disabled right now. */
  syncDisabled: boolean;
  /** Games in the store's last synced library (0 before the first sync). */
  gameCount: number;
}

/**
 * Args:
 *   storeId: the store.
 *   connected: the row's single signed-in verdict.
 *   problem: a sign-in problem to show instead of sync status, if any.
 */
export function useStoreRowState(
  storeId: StoreId,
  connected: boolean,
  problem: string | null,
): StoreRowState {
  const { t } = useTranslation();
  const { progress, isSyncing } = useSyncExternalStore(
    syncStore.subscribe,
    syncStore.getSnapshot,
  );
  const { canSync } = useSyncCooldown();
  const row = progress?.stores?.[storeId];
  const recentlyFinished = useRecentlyFinished(row?.state);
  const queued = isQueued(progress?.queued, storeId);
  const line: StoreStatusLine = problem
    ? { text: problem, tone: "error" }
    : formatStoreStatus(t, { connected, row, queued, recentlyFinished });
  // Another store's run does not block this row: a press queues behind it.
  const inRun =
    isSyncing && row !== undefined && IN_RUN_STATES.includes(row.state);
  return {
    line,
    syncDisabled: inRun || queued || !canSync,
    gameCount: progress?.store_summary?.[storeId]?.count ?? 0,
  };
}
