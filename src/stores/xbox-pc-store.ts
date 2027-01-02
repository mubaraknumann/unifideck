/**
 * xbox-pc-store: boot-time cache of the Xbox PC status snapshot.
 *
 * Modelled on `store-info-store`. The store:
 *
 *   1. Fetches `get_xbox_pc_status` once at boot (cache only on the
 *      backend, no subprocess).
 *   2. Replaces the snapshot on every `xbox_pc_state_changed` event. The
 *      payload is the whole status, so there is nothing to merge.
 *      The first event poll after a load skips this event (it may be from a
 *      prior session), so the status is fetched again once that poll is done.
 *      Otherwise a change between the first fetch and that poll is lost, which
 *      right after a plugin install left "signed out" showing until a restart.
 *   3. Gives up waiting after {@link STATUS_TIMEOUT_MS} and reports
 *      `status_unavailable`. A backend failure must not read as "the
 *      feature is off" (rule 8), so `error` is kept apart from `enabled`.
 *   4. Wraps the action RPCs, and applies any status they answer with.
 *
 * It also toasts the end of a component install. That lives here, not in
 * the QAM row, because the install runs for minutes and the QAM is usually
 * closed by the time it ends.
 *
 * React components subscribe via `useSyncExternalStore`
 * (`hooks/useXboxPcStatus`). `getSnapshot` returns the same object until
 * something changes, or the hook would loop.
 */
import { call } from "@decky/api";
import { rpcRoutes, type RouteName } from "../api/rpc-routes";
import { EventBusClient } from "../api/event-bus-client";
import { Events } from "../types/events";
import { xboxPcErrorToast } from "../lib/xbox-pc-errors";
import {
  toastText,
  headerText,
  type ToastKey,
  type ToastString,
} from "../services/toast-text";
import { showToast } from "../services/show-toast";
import type { ToastSeverity } from "../services/toast-art";
import type { XboxPcStatus } from "../types/api";

// ── Snapshot type ────────────────────────────────────────

export interface XboxPcSnapshot {
  status: XboxPcStatus | null;
  loading: boolean;
  /** An error code (`status_unavailable`), never the feature being off. */
  error: string | null;
}

/** An action RPC's outcome: the payload, or the backend's error code. */
export type XboxPcCallResult<T> =
  | { ok: true; data: T }
  | { ok: false; error: string };

/** How long boot waits for a first status before reporting an error. */
export const STATUS_TIMEOUT_MS = 8000;

/** The error code shown when no status could be read. */
export const STATUS_UNAVAILABLE = "status_unavailable";

/** Runtime install start/cancel answers. Never a top-level `success`. */
export interface RuntimeInstallAnswer {
  started?: boolean;
  cancelled?: boolean;
  reason?: string | null;
  error?: string | null;
}

// ── Wire helpers ────────────────────────────────────────

/** Whether `v` has the fields every consumer reads. */
export function isXboxPcStatus(v: unknown): v is XboxPcStatus {
  if (!v || typeof v !== "object") return false;
  const s = v as Record<string, unknown>;
  return (
    typeof s.available === "boolean" &&
    typeof s.enabled === "boolean" &&
    typeof s.runtime === "object" &&
    s.runtime !== null &&
    typeof s.account === "object" &&
    s.account !== null
  );
}

/**
 * Call `route` and read the backend envelope by hand.
 *
 * `useRPC` would throw away the error code, and `unwrapRpcEnvelope` with
 * `throwing: false` returns null for it. The code (`notice_not_acknowledged`,
 * `edge_busy`, ...) is the whole point here, so it is kept.
 */
export async function callXboxPc<T>(
  route: RouteName,
  ...args: unknown[]
): Promise<XboxPcCallResult<T>> {
  let raw: unknown;
  try {
    raw = await call<unknown[], unknown>(route, ...args);
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : String(e) };
  }
  if (raw && typeof raw === "object" && "success" in raw) {
    const env = raw as { success: boolean; error?: string | null; data?: T };
    if (!env.success) return { ok: false, error: env.error || "unknown" };
    return { ok: true, data: env.data as T };
  }
  return { ok: true, data: raw as T };
}

function sameStatus(a: XboxPcStatus | null, b: XboxPcStatus | null): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  return JSON.stringify(a) === JSON.stringify(b);
}

/** An Xbox PC store toast. */
function notify(body: ToastString, severity?: ToastSeverity): void {
  showToast({
    title: headerText("toasts.header.xboxPc"),
    body,
    duration: 7000,
    ...(severity ? { severity } : {}),
  });
}

// ── Store implementation ────────────────────────────────

type Listener = () => void;

class XboxPcStoreImpl {
  private _snapshot: XboxPcSnapshot = {
    status: null,
    loading: true,
    error: null,
  };
  private _listeners = new Set<Listener>();
  private _unsubs: (() => void)[] = [];
  private _timer: ReturnType<typeof setTimeout> | null = null;
  /** Bumped by start and stop, so a stale post-poll refetch does nothing. */
  private _generation = 0;

  /** Start the store: initial fetch, the event, and the boot timeout. */
  start(): void {
    this.stop();
    this._timer = setTimeout(() => {
      this._timer = null;
      if (this._snapshot.status == null) {
        this._set({ status: null, loading: false, error: STATUS_UNAVAILABLE });
      }
    }, STATUS_TIMEOUT_MS);
    this._unsubs.push(
      EventBusClient.subscribe(Events.XBOX_PC_STATE_CHANGED, (payload) => {
        this.apply(payload);
      }),
    );
    void this._fetch(rpcRoutes.getXboxPcStatus);
    const generation = ++this._generation;
    void EventBusClient.whenPrimed().then(() => {
      if (generation === this._generation) void this.refetch();
    });
  }

  /** Stop the event subscription and the boot timer. */
  stop(): void {
    this._generation += 1;
    for (const unsub of this._unsubs) unsub();
    this._unsubs = [];
    if (this._timer != null) clearTimeout(this._timer);
    this._timer = null;
  }

  /** Re-read the cached status (cheap; no subprocess). */
  async refetch(): Promise<void> {
    await this._fetch(rpcRoutes.getXboxPcStatus);
  }

  /** Ask the backend to re-check the account, then read the status. */
  async refresh(): Promise<void> {
    await this._fetch(rpcRoutes.refreshXboxPcStatus);
  }

  /**
   * Replace the snapshot with `status` if it is a valid one.
   *
   * Used for the event and for every RPC that answers with a status. A
   * malformed payload is ignored rather than wiping a good snapshot.
   */
  apply(status: unknown): void {
    if (!isXboxPcStatus(status)) return;
    const prev = this._snapshot.status;
    if (sameStatus(prev, status) && this._snapshot.error == null) return;
    this._set({ status, loading: false, error: null });
    this._announceRuntime(prev, status);
    this._announceDevice(prev, status);
    this._announceReset(prev, status);
  }

  // ── Actions ───────────────────────────────────────────

  /** Turn the feature on or off. `noticeVersion` acknowledges the notice. */
  async setEnabled(
    enabled: boolean,
    noticeVersion?: number,
  ): Promise<XboxPcCallResult<XboxPcStatus>> {
    const args = noticeVersion == null ? [enabled] : [enabled, noticeVersion];
    return this._statusCall(rpcRoutes.setXboxPcEnabled, ...args);
  }

  /** Start the component install. Progress arrives as events. */
  async installRuntime(): Promise<XboxPcCallResult<RuntimeInstallAnswer>> {
    const r = await callXboxPc<RuntimeInstallAnswer>(
      rpcRoutes.installXboxPcRuntime,
    );
    if (!r.ok) return r;
    const refusal = r.data?.reason || r.data?.error;
    if (r.data?.started === false && refusal) {
      return { ok: false, error: refusal };
    }
    return r;
  }

  // ── useSyncExternalStore API ──────────────────────────

  getSnapshot = (): XboxPcSnapshot => this._snapshot;

  subscribe = (listener: Listener): (() => void) => {
    this._listeners.add(listener);
    return () => this._listeners.delete(listener);
  };

  // ── Internals ─────────────────────────────────────────

  private async _statusCall(
    route: RouteName,
    ...args: unknown[]
  ): Promise<XboxPcCallResult<XboxPcStatus>> {
    const r = await callXboxPc<XboxPcStatus>(route, ...args);
    if (r.ok) this.apply(r.data);
    return r;
  }

  private async _fetch(route: RouteName): Promise<void> {
    const r = await callXboxPc<XboxPcStatus>(route);
    if (r.ok && isXboxPcStatus(r.data)) {
      this.apply(r.data);
      return;
    }
    if (!r.ok) console.warn(`[XboxPcStore] ${route} failed:`, r.error);
    // Keep a good status we already have; only a store with nothing to
    // show reports the error.
    if (this._snapshot.status == null) {
      this._set({ status: null, loading: false, error: STATUS_UNAVAILABLE });
    }
  }

  /** Toast the end of a component install (see the module docstring). */
  private _announceRuntime(
    prev: XboxPcStatus | null,
    next: XboxPcStatus,
  ): void {
    if (prev?.runtime.state !== "installing") return;
    if (next.runtime.state === "installed") {
      // A full runtime needs no toast: the sign-in toast follows. One that
      // lacks features says so, since the user loses them (rule 8).
      const missing = degradedToast(next.runtime.degraded);
      if (missing) notify(missing, "warning");
    } else if (next.runtime.state === "failed") {
      console.error(
        "[XboxPcStore] component install failed:",
        next.runtime.error,
      );
      notify(xboxPcErrorToast(next.runtime.error), "error");
    }
  }

  /**
   * Microsoft asks to confirm the sign-in for this device: a second page in
   * the same window, sometimes with a second login. Here, not in the sign-in
   * flow, so it shows however the sign-in started (Connect Microsoft too).
   */
  /** Say why a working sign-in is gone (rule 8); the window itself may not open. */
  private _announceReset(prev: XboxPcStatus | null, next: XboxPcStatus): void {
    if (next.account.reset && !prev?.account.reset) {
      notify(toastText("toasts.syncSkipped.xboxPcSignInNeeded"), "warning");
    }
  }

  private _announceDevice(prev: XboxPcStatus | null, next: XboxPcStatus): void {
    if (next.account.step !== "device" || prev?.account.step === "device") {
      return;
    }
    notify(toastText("toasts.xboxPcConfirmingDeviceBody"));
  }

  private _set(next: XboxPcSnapshot): void {
    this._snapshot = next;
    for (const listener of this._listeners) listener();
  }
}

/** Singleton, started at boot from `definePlugin`. */
/** Toast keys for the runtime features the user notices losing. */
const DEGRADED_KEYS: Record<string, ToastKey> = {
  cloud_saves: "toasts.xboxPcDegraded.cloudSaves",
  xbox_sign_in_in_game: "toasts.xboxPcDegraded.inGameSignIn",
};

/**
 * The first feature a runtime lacks, as a toast body, or null. A toast has
 * room for one; the log names them all.
 */
function degradedToast(degraded: string[]): ToastString | null {
  if (degraded.length === 0) return null;
  console.warn("[XboxPcStore] runtime lacks:", degraded.join(", "));
  return toastText(DEGRADED_KEYS[degraded[0]] ?? "toasts.xboxPcDegraded.other");
}

export const xboxPcStore = new XboxPcStoreImpl();

/** A fresh, unstarted store. For tests only. */
export function _createXboxPcStore(): XboxPcStoreImpl {
  return new XboxPcStoreImpl();
}
