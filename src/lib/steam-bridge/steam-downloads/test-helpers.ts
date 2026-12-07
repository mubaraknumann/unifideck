/**
 * Builders shared by the steam-downloads tests. Test-only (imported from
 * `*.test.ts` files and nothing else).
 */
import type { DownloadItem, DownloadQueueInfo } from "../../../types/downloads";
import type { FeedInput } from "./feed";
import type { SteamDownloadItem, SteamDownloadOverview } from "./steam-types";

export const GB = 1024 ** 3;

/** Our item. Its appid (`appIdOf`) is 3_000_000_000 + the numeric game id. */
export function ours(
  id: string,
  patch: Partial<DownloadItem> = {},
): DownloadItem {
  return {
    id: `epic:${id}`,
    store: "epic",
    game_id: id,
    game_title: `Game ${id}`,
    status: "queued",
    progress_percent: 0,
    downloaded_bytes: 0,
    total_bytes: 0,
    speed_mbps: 0,
    eta_seconds: 0,
    added_time: 0,
    storage_location: "internal",
    download_phase: "downloading",
    ...patch,
  } as DownloadItem;
}

export function appIdOf(item: DownloadItem): number | null {
  if (item.game_id === "nosc") return null;
  return 3_000_000_000 + Number(item.game_id.replace(/\D/g, "") || 0);
}

export function queue(
  patch: Partial<DownloadQueueInfo> = {},
): DownloadQueueInfo {
  return {
    success: true,
    current: null,
    active: [],
    queued: [],
    finished: [],
    state: "idle",
    suspended: false,
    ...patch,
  };
}

export function steamItem(
  appid: number,
  patch: Partial<SteamDownloadItem> = {},
): SteamDownloadItem {
  return {
    appid,
    active: false,
    paused: false,
    completed: false,
    deferred_time: 0,
    queue_index: -1,
    update_result: 0,
    update_error: "",
    completed_time: 0,
    buildid: 5,
    target_buildid: 6,
    launch_on_completion: false,
    update_type_info: [],
    ...patch,
  };
}

export function steamOverview(
  patch: Partial<SteamDownloadOverview> = {},
): SteamDownloadOverview {
  return {
    remote_client_id: "0",
    update_appid: 0,
    update_state: "None",
    paused: false,
    throttling_suspended: false,
    ...patch,
  };
}

export function input(
  q: DownloadQueueInfo | null,
  native: FeedInput["native"] = {},
): FeedInput {
  return { ours: q, appIdOf, native, samples: [], peakBps: 0 };
}
