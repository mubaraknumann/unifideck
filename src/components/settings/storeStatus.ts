/**
 * storeStatus — the status each store row shows.
 *
 * Pure, so the rules live in one tested place and the rows stay layout
 * only. The row shows something only while a sync involves the store;
 * otherwise the slot is empty. In order of precedence:
 *
 *   1. blank                  — signed out; the white icon says so.
 *   2. its row in the current run (`SyncProgress.stores[id]`):
 *        queued  → queued (an animated arrow on the row)
 *        active  → `41/120 games`, or `210/340 images` while artwork
 *                   downloads. Queued until its first game is done, so a
 *                   store whose turn has not come never reads `0/459`
 *        waiting → blank (its part is done, the run is not)
 *        error   → `Sync failed` (stays until the next run)
 *        done / cancelled → `Done` / `Cancelled` briefly, then blank
 *   3. a queued request that names it → queued
 *   4. idle → blank
 *
 * `detail` is shown in the options modal under the title, and carries
 * just what the row cannot: a failure's message.
 */
import type { TFunction } from "i18next";
import type { QueuedSync, StoreSyncRow } from "../../types/syncProgress";

export interface StoreStatusLine {
  /** The words. For a queued store they label the arrow icon. */
  text: string;
  tone: "normal" | "error";
  detail?: string;
  /** Waiting for its turn: the row draws an animated arrow, not `text`. */
  queued?: boolean;
}

export interface StoreStatusInput {
  connected: boolean;
  row?: StoreSyncRow;
  queued: boolean;
  /** The row turned `done` / `cancelled` moments ago, so say so. */
  recentlyFinished: boolean;
}

const BLANK: StoreStatusLine = { text: "", tone: "normal" };

/** Whether `queued` names `store` (`stores: null` names every store). */
export function isQueued(
  queued: QueuedSync | null | undefined,
  store: string,
): boolean {
  if (!queued) return false;
  return queued.stores === null || queued.stores.includes(store);
}

function queuedLine(t: TFunction): StoreStatusLine {
  return { text: t("storeConnections.queued"), tone: "normal", queued: true };
}

function activeLine(t: TFunction, row: StoreSyncRow): StoreStatusLine {
  // Every phase walks this store's games one at a time, so it reads as a
  // count of them. Artwork is the one step the user knows as images.
  // `count` drives the plural.
  const key =
    row.phase === "artwork"
      ? "storeConnections.progressImages"
      : "storeConnections.progressGames";
  return {
    text: t(key, { done: row.done, count: row.total }),
    tone: "normal",
  };
}

function runLine(
  t: TFunction,
  row: StoreSyncRow,
  input: StoreStatusInput,
): StoreStatusLine | null {
  switch (row.state) {
    case "queued":
      return queuedLine(t);
    case "active":
      // A phase marks every store with games `active` up front, then walks
      // them one after another, so a store whose turn has not come reads
      // 0/459. That is not "synced, found nothing"; it is still queued.
      if (row.done === 0 && row.total > 0) return queuedLine(t);
      return activeLine(t, row);
    case "waiting":
      // Its part is done and the run is not: nothing left to say.
      return BLANK;
    case "error":
      return {
        text: t("storeConnections.failed"),
        tone: "error",
        detail: row.error ?? undefined,
      };
    case "done":
      return input.recentlyFinished
        ? { text: t("storeConnections.done"), tone: "normal" }
        : null;
    case "cancelled":
      return input.recentlyFinished
        ? { text: t("storeConnections.cancelled"), tone: "normal" }
        : null;
    default:
      return null;
  }
}

/** The status for one store row. */
export function formatStoreStatus(
  t: TFunction,
  input: StoreStatusInput,
): StoreStatusLine {
  if (!input.connected) return BLANK;
  const fromRun = input.row ? runLine(t, input.row, input) : null;
  if (fromRun) return fromRun;
  if (input.queued) return queuedLine(t);
  return BLANK;
}
