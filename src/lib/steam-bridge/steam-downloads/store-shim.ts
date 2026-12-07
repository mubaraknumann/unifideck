/**
 * The seam into Steam's downloads store.
 *
 * Steam's store registers `OnDownloadItems` / `OnDownloadOverview` with
 * `SteamClient.Downloads` at Steam boot, so wrapping its methods afterwards
 * changes nothing. Every write does land in three per-client MobX maps,
 * though (`m_DownloadItems`, `m_DownloadOverview`, `m_DownloadHistory`), and
 * every surface reads them. So each map gets its own `set`: for the local
 * client it stores Steam's value merged with ours, and remembers Steam's
 * value so ours can be re-merged whenever our queue changes. Remote clients
 * pass through untouched.
 *
 * Measured live (beta CL 11272995): the page, the top-bar indicator, the
 * footer hint and the game page's bar all re-render on each `set`, and
 * restoring the maps' `set` plus one re-`set` of Steam's own values puts
 * Steam back exactly as it was.
 */
import { findExportInModule } from "../steam-modules";
import { patchSlot } from "../native-app-details/slot-patch";
import {
  LOCAL_CLIENT,
  type NativeDownloads,
  type SteamDownloadItem,
  type SteamDownloadOverview,
  type SteamHistorySample,
} from "./steam-types";

interface ObservableMapLike<V> {
  get(key: string): V | undefined;
  set(key: string, value: V): unknown;
}

/** The parts of Steam's downloads store we touch. */
export interface SteamDownloadsStore {
  m_DownloadItems: ObservableMapLike<SteamDownloadItem[]>;
  m_DownloadOverview: ObservableMapLike<SteamDownloadOverview>;
  m_DownloadHistory: ObservableMapLike<SteamHistorySample[]>;
  m_fnCallbackDownloadItemsChanged?: { Dispatch(changed: boolean): void };
  RegisterForDownloadItemsUpdate: (cb: (changed: boolean) => void) => unknown;
}

const NEEDLES = ["RegisterForDownloadItemsUpdate", "m_DownloadItems"];

function isMapLike(v: unknown): boolean {
  return (
    !!v &&
    typeof (v as { get?: unknown }).get === "function" &&
    typeof (v as { set?: unknown }).set === "function"
  );
}

export function isDownloadsStore(v: unknown): v is SteamDownloadsStore {
  if (!v || typeof v !== "object") return false;
  const s = v as Record<string, unknown>;
  return (
    typeof s.RegisterForDownloadItemsUpdate === "function" &&
    isMapLike(s.m_DownloadItems) &&
    isMapLike(s.m_DownloadOverview) &&
    isMapLike(s.m_DownloadHistory)
  );
}

/** Steam's downloads store singleton, on a webpack or a Vite build. */
export function findDownloadsStore(): SteamDownloadsStore | null {
  try {
    return findExportInModule(NEEDLES, isDownloadsStore);
  } catch {
    return null;
  }
}

export interface Merger {
  items(
    native: SteamDownloadItem[] | undefined,
  ): SteamDownloadItem[] | undefined;
  overview(
    native: SteamDownloadOverview | undefined,
  ): SteamDownloadOverview | undefined;
  history(
    native: SteamHistorySample[] | undefined,
  ): SteamHistorySample[] | undefined;
}

export interface StoreShim {
  /** Steam's own (unmerged) local values, as last written by Steam. */
  native(): NativeDownloads;
  /** Re-merge ours into the store now. */
  refresh(): void;
  dispose(): void;
}

type MapKey = "m_DownloadItems" | "m_DownloadOverview" | "m_DownloadHistory";
const MAPS: ReadonlyArray<[MapKey, keyof Merger, keyof NativeDownloads]> = [
  ["m_DownloadItems", "items", "items"],
  ["m_DownloadOverview", "overview", "overview"],
  ["m_DownloadHistory", "history", "history"],
];

type SetFn = (key: string, value: unknown) => unknown;

/** Merge ours into `store` until disposed. */
export function installStoreShim(
  store: SteamDownloadsStore,
  merger: Merger,
): StoreShim {
  const native: NativeDownloads = {};
  const originals: Partial<Record<MapKey, SetFn>> = {};
  const disposers: Array<() => void> = [];

  const merge = (field: keyof Merger, value: unknown): unknown =>
    (merger[field] as (v: unknown) => unknown)(value);

  for (const [mapKey, field, nativeKey] of MAPS) {
    const map = store[mapKey] as unknown as Record<string, unknown>;
    (native as Record<string, unknown>)[nativeKey] = (
      map as unknown as ObservableMapLike<unknown>
    ).get(LOCAL_CLIENT);
    disposers.push(
      patchSlot<SetFn>(map, "set", (original) => {
        originals[mapKey] = original;
        return function (this: unknown, key: string, value: unknown) {
          if (String(key) !== LOCAL_CLIENT)
            return original.call(this, key, value);
          (native as Record<string, unknown>)[nativeKey] = value;
          let merged = value;
          try {
            merged = merge(field, value);
          } catch (e) {
            console.error("[Unifideck SteamDownloads] merge failed:", e);
          }
          return original.call(this, key, merged);
        };
      }),
    );
  }

  const writeAll = (
    pick: (field: keyof Merger, nativeValue: unknown) => unknown,
  ) => {
    for (const [mapKey, field, nativeKey] of MAPS) {
      const set = originals[mapKey];
      const value = (native as Record<string, unknown>)[nativeKey];
      if (!set || value === undefined) continue;
      set.call(store[mapKey], LOCAL_CLIENT, pick(field, value));
    }
    try {
      store.m_fnCallbackDownloadItemsChanged?.Dispatch(true);
    } catch (e) {
      console.warn("[Unifideck SteamDownloads] dispatch failed:", e);
    }
  };

  return {
    native: () => ({ ...native }),
    refresh() {
      try {
        writeAll((field, value) => merge(field, value));
      } catch (e) {
        console.error("[Unifideck SteamDownloads] refresh failed:", e);
      }
    },
    dispose() {
      for (const d of disposers.reverse()) d();
      // Put Steam's own values back so ours disappear at once.
      try {
        writeAll((_field, value) => value);
      } catch (e) {
        console.warn("[Unifideck SteamDownloads] restore failed:", e);
      }
    },
  };
}
