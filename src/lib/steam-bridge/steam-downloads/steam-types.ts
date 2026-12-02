/**
 * Shapes of Steam's downloads store, as measured on the running client
 * (beta CL 11272995, 2026-12-02; see docs/feasibility/steam-downloads-page.md).
 *
 * Only the fields we write or read are typed. Everything else in Steam's
 * objects is carried through untouched (`...native`).
 */

/** `EAppUpdateProgress`: index into a `progress[]` array. */
export const Stage = {
  VerifyingInstalled: 0,
  Preallocating: 1,
  Download: 2,
  Staging: 3,
  VerifyingStaged: 4,
  Copying: 5,
  Committing: 6,
} as const;
export const STAGE_COUNT = 7;
/** `EAppUpdateContentType`: Content, Workshop, Shader. */
export const CONTENT_TYPE_COUNT = 3;

export interface StageProgress {
  bytes_in_progress: number;
  bytes_total: number;
  estimated_time_remaining_sec: number;
}

export interface UpdateTypeInfo {
  has_update: boolean;
  completed: boolean;
  progress: StageProgress[];
  overall_percent_complete: number;
  overall_estimated_time_remaining_sec: number;
}

/** One row of `m_DownloadItems.get(clientId)`. */
export interface SteamDownloadItem {
  appid: number;
  active: boolean;
  paused: boolean;
  completed: boolean;
  deferred_time: number;
  queue_index: number;
  update_result: number;
  update_error: string;
  completed_time: number;
  buildid: number;
  target_buildid: number;
  launch_on_completion: boolean;
  update_type_info: UpdateTypeInfo[];
  [k: string]: unknown;
}

/** `m_DownloadOverview.get(clientId)`. */
export interface SteamDownloadOverview {
  remote_client_id?: string;
  update_appid: number;
  update_state?: string;
  paused: boolean;
  update_is_install?: boolean;
  update_start_time?: number;
  update_network_bytes_per_second?: number;
  update_peak_network_bytes_per_second?: number;
  update_disc_bytes_per_second?: number;
  progress?: StageProgress[];
  overall_percent_complete?: number;
  overall_estimated_time_remaining_sec?: number;
  [k: string]: unknown;
}

/** One sample of `m_DownloadHistory.get(clientId)` (the speed graph). */
export interface SteamHistorySample {
  appid: number;
  rt_sample_time: number;
  disc_bytes_per_second: number;
  network_bytes_per_second: number;
  is_upload: boolean;
}

/** The three per-client values the store keeps for the local client. */
export interface NativeDownloads {
  items?: SteamDownloadItem[];
  overview?: SteamDownloadOverview;
  history?: SteamHistorySample[];
}

/** The local client's key in every per-client map. */
export const LOCAL_CLIENT = "0";
