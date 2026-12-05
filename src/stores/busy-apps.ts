/**
 * Which games have an install-state action in flight (uninstall, update).
 *
 * `useGameActions` used to keep its busy flag per hook instance, and the
 * game page mounts several (Steam's action button, the trash button, the
 * QAM row), so an uninstall started from one left the others pressable.
 * This is the one per-game flag they all read.
 */
type Listener = () => void;

const busy = new Map<number, number>();
const listeners = new Set<Listener>();
let version = 0;

function emit(): void {
  version++;
  for (const l of listeners) l();
}

/** Mark `appId` busy until the returned release is called. Re-entrant. */
export function markAppBusy(appId: number): () => void {
  busy.set(appId, (busy.get(appId) ?? 0) + 1);
  emit();
  let released = false;
  return () => {
    if (released) return;
    released = true;
    const n = (busy.get(appId) ?? 1) - 1;
    if (n <= 0) busy.delete(appId);
    else busy.set(appId, n);
    emit();
  };
}

export function isAppBusy(appId: number | null | undefined): boolean {
  return appId != null && busy.has(appId);
}

export function subscribeBusyApps(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Snapshot token for useSyncExternalStore: changes on every mark/release. */
export function busyAppsVersion(): number {
  return version;
}
