/**
 * Our downloads in Steam's own download experience.
 *
 * Steam's Downloads page (hero, speed graph, Up Next, Unscheduled,
 * Completed), the top-bar download indicator, the footer hint and the game
 * page's download bar all draw our downloads with Steam's own components:
 *
 *  - `store-shim.ts` merges our queue into Steam's downloads store;
 *  - `feed.ts` decides what each of our items looks like there;
 *  - `actions-shim.ts` + `actions.ts` answer Steam's buttons on our rows.
 *
 * Installed once at boot. When Steam's store cannot be found the surface is
 * reported off and our downloads stay where they always were: the Downloads
 * tab of our Quick Access panel.
 */
import { call } from "@decky/api";
import { rpcRoutes } from "../../../api/rpc-routes";
import { unwrapRpcEnvelope } from "../../../api/useRPC";
import { resolveAppIdFromStoreGame } from "../../library-filters";
import { downloadStore } from "../../../stores/download-store";
import type { DownloadItem } from "../../../types/downloads";
import { toUnsignedAppId } from "../appid";
import { reportSurface } from "../steam-modules/health";
import type { RouteContext } from "./actions";
import { installActionShim } from "./actions-shim";
import { createHeroStoreChip } from "./hero-store-chip";
import { confirmCancelDownload } from "../../../components/modals/cancel-download-confirm";
import {
  layout,
  mergeHistory,
  mergeItems,
  mergeOverview,
  ratesOf,
  type FeedInput,
  type Layout,
} from "./feed";
import { RateHistory } from "./rate-history";
import {
  findDownloadsStore,
  installStoreShim,
  type StoreShim,
} from "./store-shim";

export const SURFACE = "steam-downloads";
const COST =
  "Unifideck downloads in Steam's Downloads page, download icon and game page bar";
/** Re-merges are coalesced: progress events can arrive many times a second. */
const REFRESH_DELAY_MS = 150;
const SAMPLE_MS = 1000;

let active = false;

/** True while our downloads are drawn by Steam (our own game-page bar then
 *  steps aside, or there would be two). */
export function isSteamDownloadsActive(): boolean {
  return active;
}

/** Steam's Downloads page reads `overview.appid` of every row unchecked, so
 *  one row whose shortcut Steam does not have crashes the whole page. */
function steamHasApp(appid: number): boolean {
  const { appStore } = window as unknown as {
    appStore?: { GetAppOverviewByAppID?: (id: number) => unknown };
  };
  return !!appStore?.GetAppOverviewByAppID?.(appid);
}

/** The item's shortcut appid; null when Steam has no such shortcut (removed,
 *  or added by a sync and not loaded yet). Our own cache can still list it. */
function appIdOf(item: DownloadItem): number | null {
  const id = resolveAppIdFromStoreGame(item.store, item.game_id);
  if (id == null) return null;
  const appid = toUnsignedAppId(id);
  return steamHasApp(appid) ? appid : null;
}

function rowKey(lay: Layout): string {
  return lay.rows.map((r) => r.appid).join();
}

function splitId(item: DownloadItem): [string, string] {
  return [item.store, item.game_id];
}

async function rpc(route: string, ...args: unknown[]): Promise<unknown> {
  const raw = await call<unknown[], unknown>(route, ...args);
  const data = unwrapRpcEnvelope<unknown>(raw, { route, throwing: false });
  void downloadStore.refetch();
  return data;
}

export const downloadRpc: RouteContext["rpc"] = {
  pause: (item) => rpc(rpcRoutes.pauseDownload, ...splitId(item)),
  resume: (item, startNow) =>
    rpc(rpcRoutes.resumeDownload, ...splitId(item), startNow),
  setPaused: (paused) => rpc(rpcRoutes.setDownloadPaused, paused),
  move: (item, index) =>
    rpc(rpcRoutes.setDownloadQueueIndex, ...splitId(item), index),
  cancel: (item) => rpc(rpcRoutes.cancelDownload, ...splitId(item)),
  clearHistory: (item) => rpc(rpcRoutes.clearDownloadHistory, item.id),
};

/** Start the integration. Returns a disposer, or null when unavailable. */
export function startSteamDownloads(): (() => void) | null {
  const downloads = (
    window as unknown as {
      SteamClient?: { Downloads?: Record<string, unknown> };
    }
  ).SteamClient?.Downloads;
  const store = findDownloadsStore();
  if (!store || !downloads) {
    reportSurface(SURFACE, "off", {
      detail: !store
        ? "Steam's downloads store (RegisterForDownloadItemsUpdate + m_DownloadItems)"
        : "SteamClient.Downloads",
      cost: COST,
    });
    return null;
  }

  const rates = new RateHistory();
  let shim: StoreShim | null = null;
  let current: Layout | null = null;

  const input = (): FeedInput => ({
    ours: downloadStore.getSnapshot().queue,
    appIdOf,
    native: shim?.native() ?? {},
    samples: rates.samples,
    peakBps: rates.peak,
  });
  const layoutNow = (): Layout => {
    current = layout(input());
    return current;
  };

  shim = installStoreShim(store, {
    items: (native) => mergeItems(native, layoutFor({ items: native })),
    overview: (native) =>
      mergeOverview(native, layoutFor({ overview: native }), rates.peak),
    history: (native) =>
      mergeHistory(native, layoutFor({ history: native }), rates.samples),
  });

  /** Layout as if Steam had just written `fresh`. */
  function layoutFor(fresh: FeedInput["native"]): Layout {
    const base = input();
    current = layout({ ...base, native: { ...base.native, ...fresh } });
    return current;
  }

  let timer: ReturnType<typeof setTimeout> | null = null;
  const scheduleRefresh = () => {
    if (timer) return;
    timer = setTimeout(() => {
      timer = null;
      shim?.refresh();
    }, REFRESH_DELAY_MS);
  };

  const chip = createHeroStoreChip();
  const sampleHero = () => {
    const before = current ? rowKey(current) : "";
    const lay = layoutNow();
    // A shortcut appeared or was removed: no download event reports that.
    if (rowKey(lay) !== before) scheduleRefresh();
    const hero = lay.hero;
    // Once a second is often enough for a decoration, and it follows route
    // changes as well as hero changes without a listener of its own.
    chip.update(hero ? { appid: hero.appid, store: hero.item.store } : null);
    if (!hero) {
      rates.reset();
      return;
    }
    const { net, disk } = ratesOf(hero.item);
    rates.sample(hero.appid, net, disk, Math.floor(Date.now() / 1000));
    scheduleRefresh();
  };
  const sampler = setInterval(sampleHero, SAMPLE_MS);
  const unsubscribe = downloadStore.subscribe(scheduleRefresh);

  const unwrapActions = installActionShim(downloads, () => ({
    layout: current ?? layoutNow(),
    queue: downloadStore.getSnapshot().queue,
    rpc: downloadRpc,
    confirmCancel: confirmCancelDownload,
  }));

  active = true;
  shim.refresh();
  reportSurface(SURFACE, "ok");

  // Read-only view for diagnostics and the on-device e2e check
  // (scripts/e2e/steam-downloads.mjs): what we placed where, and Steam's own
  // unmerged values.
  const diag = window as unknown as { __unifideckSteamDownloads?: unknown };
  diag.__unifideckSteamDownloads = {
    layout: () => layoutNow(),
    native: () => shim?.native() ?? {},
    store,
  };

  return () => {
    active = false;
    delete diag.__unifideckSteamDownloads;
    clearInterval(sampler);
    chip.dispose();
    if (timer) clearTimeout(timer);
    unsubscribe();
    unwrapActions();
    shim?.dispose();
    shim = null;
  };
}
