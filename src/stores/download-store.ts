/**
 * download-store — boot-time singleton for download queue state.
 *
 * Replaces the QAM-bound EventBus subscriptions and initial
 * `get_download_queue` RPC that previously lived inside
 * `<DownloadProvider>`. The store:
 *
 *   1. Fetches the initial queue at boot via `get_download_queue`.
 *   2. Subscribes to all DOWNLOAD_* events to keep the snapshot
 *      current even while the QAM is closed.
 *   3. Handles `UBISOFT_INSTALL_LAUNCH_REQUESTED` — critical for
 *      opening UPC in Gaming Mode when the QAM is closed.
 *   4. Calls `invalidateGameInfo` + `bumpGameStateVersion` on
 *      terminal download events so AppDetails shows fresh state.
 *
 * React components subscribe via `useSyncExternalStore` through
 * the thin `<DownloadProvider>` wrapper (which now only provides
 * mutation actions and the reactive snapshot).
 */
import { call } from "@decky/api";
import { rpcRoutes } from "../api/rpc-routes";
import { unwrapRpcEnvelope } from "../api/useRPC";
import type { EventName } from "../types/events";
import { EventBusClient } from "../api/event-bus-client";
import { invalidateGameInfo } from "../hooks/useGameInfo";
import { bumpGameStateVersion } from "../lib/game-state-version";
import { invalidateGameSize } from "../lib/game-size-cache";
import { downloadErrorToast } from "../lib/download-errors";
import { headerText } from "../services/toast-text";
import { showToast } from "../services/show-toast";
import { launchUbisoftInstallViaShortcut } from "../utils/ubisoftShortcutLaunch";
import { launchBattlenetInstallViaShortcut } from "../utils/battlenetShortcutLaunch";
import { specifyNamedCompatTool } from "../lib/steam-bridge/shortcut-types";
import { toUnsignedAppId } from "../lib/steam-bridge/appid";

/**
 * Wrapper stores whose install flow needs the frontend to open their vendor
 * client. `[event, launcher, label]` — adding EA App is one more row.
 */
const WRAPPER_INSTALL_LAUNCHERS: ReadonlyArray<
  readonly [
    EventName,
    (storeGameId: string) => Promise<{ success: boolean; error?: string }>,
    string,
  ]
> = [
  [
    "ubisoft_install_launch_requested",
    (id) =>
      launchUbisoftInstallViaShortcut(id, {
        UNIFIDECK_UBISOFT_ACTION: "install",
      }),
    "Ubisoft UPC",
  ],
  [
    "battlenet_install_launch_requested",
    launchBattlenetInstallViaShortcut,
    "Battle.net",
  ],
];
import type { DownloadItem, DownloadQueueInfo } from "../types/downloads";

// ── Helpers (moved from DownloadContext) ─────────────────

/** Pull the queue item out of any `DOWNLOAD_*` payload.
 *  All of them carry the same `item` the `get_download_queue` RPC
 *  returns, so no field translation is needed — and `item.id` is
 *  already the `"<store>:<game_id>"` string the backend builds. */
function extractItem(payload: unknown): DownloadItem | null {
  if (!payload || typeof payload !== "object") return null;
  const item = (payload as { item?: unknown }).item;
  if (!item || typeof item !== "object") return null;
  const id = (item as { id?: unknown }).id;
  return typeof id === "string" && id ? (item as DownloadItem) : null;
}

/** Pull the appId out of a DOWNLOAD_* terminal event payload. */
function extractAppId(payload: unknown): number | null {
  if (!payload || typeof payload !== "object") return null;
  const game = (payload as { game?: { app_id?: unknown } }).game;
  if (!game || typeof game !== "object") return null;
  const id = (game as { app_id?: unknown }).app_id;
  return typeof id === "number" ? id : null;
}

/**
 * A fresh install names the Proton its prefix was set up on (latest GE).
 * Make it the game's Steam compatibility tool (Properties > Compatibility),
 * which every launch reads first, so the user sees it and can change it.
 * Updates and existing games carry none and keep their setting.
 */
function applyInstallProton(payload: unknown): void {
  const tool = extractItem(payload)?.proton_tool;
  const appId = extractAppId(payload);
  if (!tool || appId == null) return;
  specifyNamedCompatTool(toUnsignedAppId(appId), tool);
  console.log(
    `[DownloadStore] compatibility tool for appId=${appId} set to ${tool}`,
  );
}

/** Pull the failure reason + title out of a `download_failed` payload.
 *  The event carries both `item.error_message` (the folded CLI tail)
 *  and a top-level `error` — prefer the item's message, fall back to
 *  the top-level one. */
function extractFailure(payload: unknown): {
  error?: string;
  title?: string;
} {
  if (!payload || typeof payload !== "object") return {};
  const item = extractItem(payload);
  const itemError = item?.error_message;
  const topError = (payload as { error?: unknown }).error;
  return {
    error:
      typeof itemError === "string" && itemError
        ? itemError
        : typeof topError === "string"
        ? topError
        : undefined,
    title: typeof item?.game_title === "string" ? item.game_title : undefined,
  };
}

/**
 * Merge a `download_progress` payload into the snapshot.
 *
 * Returns `prev` *unchanged* — the same object, so `useSyncExternalStore`
 * skips the re-render — whenever the event doesn't describe the row on
 * screen. The previous version wrote every progress event onto
 * `queue.current` without checking whose it was, which is only harmless
 * while the backend's `max_concurrent` is 1.
 *
 * Exported for unit tests: this is pure, the surrounding store is not.
 */
export function mergeProgressIntoSnapshot(
  prev: DownloadSnapshot,
  payload: unknown,
): DownloadSnapshot {
  const queue = prev.queue;
  const item = extractItem(payload);
  if (!queue || !item) return prev;
  const active = queue.active ?? [];
  const idx = active.findIndex((row) => row.id === item.id);
  const isCurrent = queue.current?.id === item.id;
  if (idx < 0 && !isCurrent) return prev;
  const nextActive =
    idx < 0
      ? active
      : active.map((row, i) => (i === idx ? { ...row, ...item } : row));
  return {
    ...prev,
    queue: {
      ...queue,
      active: nextActive,
      current:
        isCurrent && queue.current
          ? { ...queue.current, ...item }
          : queue.current,
    },
  };
}

/** Normalise the backend's queue shape to the frontend DTO. */
function adaptQueue(raw: unknown): DownloadQueueInfo {
  const obj =
    typeof raw === "object" && raw !== null
      ? (raw as Record<string, unknown>)
      : {};
  const queued = Array.isArray(obj.queued)
    ? (obj.queued as DownloadItem[])
    : [];
  const running = Array.isArray(obj.running)
    ? (obj.running as DownloadItem[])
    : [];
  const finished = Array.isArray(obj.finished)
    ? (obj.finished as DownloadItem[])
    : [];
  const current =
    (obj.current as DownloadItem | undefined) ?? running[0] ?? null;
  // `current` first, then any other running row (a finished game still
  // setting up its prefix next to the one downloading).
  const active = current
    ? [current, ...running.filter((row) => row.id !== current.id)]
    : running;
  return {
    success: true,
    queued,
    finished,
    current,
    active,
    state: running.length > 0 ? "running" : "idle",
    suspended: obj.suspended === true,
  };
}

// ── Snapshot type ────────────────────────────────────────

export interface DownloadSnapshot {
  queue: DownloadQueueInfo | null;
  loading: boolean;
  /** Set when the last queue read failed; cleared by the next success. A
   *  failed first read used to leave `loading` true forever, so the
   *  Downloads tab rendered nothing at all. */
  error?: boolean;
}

// ── Store implementation ────────────────────────────────

type Listener = () => void;

class DownloadStoreImpl {
  private _snapshot: DownloadSnapshot = { queue: null, loading: true };
  private _listeners = new Set<Listener>();
  private _unsubs: (() => void)[] = [];
  private _wrapperLaunched = new Set<string>();

  /** Start subscriptions and initial fetch. */
  start(): void {
    void this._fetchQueue();

    this._unsubs.push(
      EventBusClient.subscribe("download_queued", () => this._fetchQueue()),
    );

    this._unsubs.push(
      EventBusClient.subscribe("download_started", () => {
        EventBusClient.bumpToFast();
        void this._fetchQueue();
      }),
    );

    this._unsubs.push(
      EventBusClient.subscribe("download_progress", (payload) => {
        this._setSnapshot((prev) => mergeProgressIntoSnapshot(prev, payload));
      }),
    );

    const onTerminal = (payload: Record<string, unknown>) => {
      const appId = extractAppId(payload);
      if (appId != null) {
        invalidateGameInfo(appId);
        bumpGameStateVersion(appId);
        // An install/update that just ended moved the game's bytes on disk.
        // The install-state flip covers a first install; this also covers an
        // update, where `installed` never changes and nothing else would tell
        // the size caches to forget.
        invalidateGameSize(appId);
      }
      // `item.id` is the same `"<store>:<game_id>"` key the wrapper-install
      // signal sends as `store_game_id`, so it clears the dedup entry.
      const itemId = extractItem(payload)?.id;
      if (itemId) this._wrapperLaunched.delete(itemId);
      void this._fetchQueue();
    };

    // A failed install used to surface only as a bare red "Failed" badge —
    // the backend already folds the real error into the payload, so toast it.
    const onFailed = (payload: Record<string, unknown>) => {
      onTerminal(payload);
      const { error, title } = extractFailure(payload);
      if (!error) return;
      console.error(
        `[DownloadStore] install failed: ${title ?? ""} — ${error}`,
      );
      showToast({
        // The queue runs in the background, so the header names the game.
        title: title
          ? headerText("toasts.header.downloadGame", { title })
          : headerText("toasts.header.download"),
        body: downloadErrorToast(error),
        duration: 7500,
        severity: "error",
        ...(title ? { gameTitle: title } : {}),
      });
    };

    this._unsubs.push(
      EventBusClient.subscribe("download_complete", (payload) => {
        applyInstallProton(payload);
        onTerminal(payload);
      }),
    );
    this._unsubs.push(EventBusClient.subscribe("download_failed", onFailed));
    this._unsubs.push(
      EventBusClient.subscribe("download_cancelled", onTerminal),
    );

    // The authoritative install-state signal, and the reason `onTerminal`'s
    // invalidation above is not sufficient on its own.
    //
    // DOWNLOAD_COMPLETE is emitted *before* the backend runs its post-install
    // hook, and that hook is where the shortcut actually flips to installed.
    // The two are far apart on the Epic path: measured 16:21:09.720 ->
    // 16:21:15.645, **5.9 s**, installing Among Us. So the refetch that
    // `onTerminal` triggers asks the backend before it has flipped anything
    // and caches `is_installed: false`. `usePlaySection` then renders
    // "Install" for a game that is fully installed, and nothing corrects it,
    // because a terminal download event only ever arrives once — the page had
    // to be closed and reopened to remount the hook and refetch.
    //
    // `mark_installed` emits this event once the flip has actually happened,
    // so it is the point at which the cached answer is worth throwing away.
    // Sizes are already invalidated for this event in `library-filters`; the
    // per-game info cache and state version are what nothing else touches.
    this._unsubs.push(
      EventBusClient.subscribe("shortcut_install_state_changed", (payload) => {
        const appId = (payload as { app_id?: unknown }).app_id;
        if (typeof appId !== "number") return;
        invalidateGameInfo(appId);
        bumpGameStateVersion(appId);
      }),
    );

    // Wrapper-store installs — open the vendor client via Steam's RunGame.
    // The backend cannot spawn it: in Gaming Mode a bare subprocess has no
    // gamescope session and the window never appears.
    //
    // One subscription per store, built from a table so adding EA App is a
    // row rather than another copy of this block. The dedup set is shared
    // because the key is the full `store:game_id`.
    for (const [event, launch, label] of WRAPPER_INSTALL_LAUNCHERS) {
      this._unsubs.push(
        EventBusClient.subscribe(event, (payload) => {
          const storeGameId = (payload as { store_game_id?: unknown })
            .store_game_id;
          if (typeof storeGameId !== "string" || !storeGameId) return;
          if (this._wrapperLaunched.has(storeGameId)) return;
          this._wrapperLaunched.add(storeGameId);
          void launch(storeGameId).then((result) => {
            if (!result.success) {
              this._wrapperLaunched.delete(storeGameId);
              console.error(
                `[DownloadStore] ${label} RunGame failed:`,
                result.error,
              );
            }
          });
        }),
      );
    }
  }

  /** Stop all subscriptions. */
  stop(): void {
    for (const unsub of this._unsubs) unsub();
    this._unsubs = [];
  }

  /** Re-fetch the queue from the backend. */
  async refetch(): Promise<void> {
    await this._fetchQueue();
  }

  // ── useSyncExternalStore API ──────────────────────────

  getSnapshot = (): DownloadSnapshot => this._snapshot;

  subscribe = (listener: Listener): (() => void) => {
    this._listeners.add(listener);
    return () => this._listeners.delete(listener);
  };

  // ── Internals ─────────────────────────────────────────

  private async _fetchQueue(): Promise<void> {
    try {
      const raw = await call<[], unknown>(rpcRoutes.getDownloadQueue);
      const data = unwrapRpcEnvelope<unknown>(raw, {
        route: rpcRoutes.getDownloadQueue,
        throwing: false,
      });
      this._setSnapshot({ queue: adaptQueue(data), loading: false });
    } catch (e) {
      console.warn("[DownloadStore] fetch failed:", e);
      // Keep any queue already shown; only say "failed" when there is none.
      this._setSnapshot((prev) => ({ ...prev, loading: false, error: true }));
    }
  }

  private _setSnapshot(
    update: DownloadSnapshot | ((prev: DownloadSnapshot) => DownloadSnapshot),
  ): void {
    const next = typeof update === "function" ? update(this._snapshot) : update;
    this._snapshot = next;
    this._emit();
  }

  private _emit(): void {
    for (const listener of this._listeners) listener();
  }
}

/** Singleton — started at boot from `definePlugin`. */
export const downloadStore = new DownloadStoreImpl();
