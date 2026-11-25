/**
 * Backend RPC contract — TypeScript mirror of `core/types/`.
 *
 * Every dataclass exposed via `to_dict()` on the Python side
 * has its TS interface here. Field names use the wire format
 * (snake_case) so JSON parsing is a no-op cast — no runtime
 * adapter, no field rename pass.
 *
 * If a field is added on the backend dataclass, it MUST be
 * added here in the same PR that lands the backend change.
 * The contract is enforced by reviewers, not by tooling
 * (TypeScript can't see Python).
 */
import type { CompatTrack } from "../lib/steam-bridge/compat-packed";

/** One verification test-result row in the compatibility details
 *  modal. ``passed === true`` renders a green checkmark; ``false``
 *  renders a yellow warning.
 *
 *  Carries Valve's own ``loc_token``, localised at render time through
 *  the Steam client (see ``lib/compat-tokens.ts``). ``text`` appears
 *  only on cache entries written before that rework and holds
 *  pre-resolved English. */
export interface CompatTestResult {
  token?: string;
  text?: string;
  passed: boolean;
}

/** One device's rating for a game. */
export interface CompatTrackInfo {
  /** ``0`` unknown, ``1`` unsupported, ``2`` playable, ``3`` verified.
   *  For the ``steamos`` track ``2`` means "SteamOS Compatible" and
   *  ``3`` is never used. */
  category: 0 | 1 | 2 | 3;
  status: string;
  test_results: CompatTestResult[];
}

/** Rich display metadata for the game info panel — sourced from
 *  Steam Store appdetails (preferred), UnifiDB, and Metacritic
 *  (fallback). Returned by ``get_game_metadata_display``. Kept
 *  separate from {@link Game} so install-state and
 *  display-metadata can be cached and refreshed independently. */
export interface GameMetadata {
  /** Real Steam App ID when the shortcut was resolved to a Steam
   *  store entry, ``0`` otherwise. Gates the steam:// nav buttons. */
  steam_app_id: number;
  /** True when ``steam_app_id`` corresponds to a real Steam Store
   *  page (validated against the cached appdetails payload). */
  has_steam_store_page: boolean;
  store: StoreId;
  /** Third-party store landing URL — used when no Steam page exists. */
  store_url: string;
  title: string;
  developer: string;
  publisher: string;
  release_date: string;
  metacritic: number | null;
  description: string;
  /** Which rating track describes the device this is running on —
   *  resolved by the backend from DMI, so the UI never guesses. */
  compat_device: CompatTrack;
  /** Every device's rating, keyed by track. Shipping all of them costs
   *  nothing at one game and leaves room to show cross-device ratings
   *  without another RPC. */
  compat: Record<CompatTrack, CompatTrackInfo>;
  genres: string[];
  homepage_url?: string;
  /** Whether THIS store's copy of the game has native cloud saves.
   *  ``null``/absent = unknown (no enriched entry), and the UI stays quiet
   *  rather than claiming an absence. Known before the game is installed, so
   *  it can inform which storefront's copy to download. */
  cloud_saves?: boolean | null;
}

/** Universal `Game` representation aggregated from any store. */
export interface Game {
  id: string;
  store_game_id: string;
  title: string;
  store: StoreId;
  /** Adapter-normalised install flag (set by ``adaptGame`` on the
   *  app-details path). NOTE: raw rows straight off
   *  ``get_all_unifideck_games`` do NOT carry this — they carry
   *  ``installed`` (the wire field, below). Read ``installed ?? is_installed``
   *  when consuming un-adapted rows. */
  is_installed: boolean;
  /** Raw wire field from ``asdict(Game)`` (backend ``Game.installed``).
   *  Present on un-adapted RPC rows; ``adaptGame`` folds it into
   *  ``is_installed``. */
  installed?: boolean;
  cover_image?: string;
  install_path?: string;
  executable?: string;
  app_id?: number;
  steam_app_id?: number;
  ownership_type?: OwnershipType;
  store_tags?: GameTag[];
  size_bytes?: number;
  /** Shared key for every cross-store copy of this title (see backend
   *  ``core.game_grouping``), absent/null when this is the only copy.
   *  Display-only — grouping never changes which shortcuts exist. */
  dedupe_group_id?: string | null;
  /** Recognised edition/variant suffix stripped out of ``title`` for
   *  matching (e.g. ``"Ultimate Edition"``), null when none. */
  edition_label?: string | null;
  /** Real Steam AppID of a native copy of this title the user already
   *  owns, when the backend found a title match against the Steam
   *  library. Null when no such match exists. Independent of
   *  `dedupe_group_id` — a singleton title can still have this set. */
  steam_owned_app_id?: number | null;
  /** Edition/variant suffix extracted from the Steam-owned copy's own
   *  title (e.g. "The Final Cut"), null when `steam_owned_app_id` is
   *  unset or that title carries no recognised suffix. NOT guaranteed
   *  to match this game's own `edition_label` — title-matching tolerates
   *  edition differences on purpose. */
  steam_owned_edition_label?: string | null;
  /** Where a browser game opens (``GameTag`` ``browser``): an xCloud play
   *  URL or an itch.io game page. From the backend's
   *  ``metadata.browser_url``; absent for every installable game. */
  browser_url?: string;
  /** Xbox PC install facts (``GameTag`` ``xbox_pc``), from the backend's
   *  ``metadata.xbox_pc``. Absent on every other row. */
  xbox_pc?: XboxPcInfo;
}

/** Why an Xbox PC title can be listed but not installed. */
export type XboxPcAccess =
  | "owned"
  | "gamepass"
  | "ea_play"
  | "ubisoft_plus"
  | "unknown_plan"
  | "none";

/** One installable package of an Xbox PC title with several choices. */
export interface XboxPcChoice {
  content_id: string;
  product_id: string;
  title: string;
  kind: string;
  size_bytes: number | null;
}

/** ``metadata.xbox_pc`` on a row tagged ``xbox_pc``.
 *
 *  ``state`` says what Install can do: ``ready`` installs, ``choice`` needs
 *  a package choice (no picker in v1), ``not_supported`` is listed only
 *  (``reason`` says why), and ``license_not_confirmed`` is an installed
 *  game whose entitlement the last library read did not confirm. */
export interface XboxPcInfo {
  v: number;
  state: "ready" | "choice" | "not_supported" | "license_not_confirmed";
  reason: string | null;
  access: XboxPcAccess;
  plan_id: string | null;
  product_id: string;
  target_id: string;
  content_id: string | null;
  choices: XboxPcChoice[];
  size_bytes: number | null;
  market: string;
  end_date: string | null;
}

/** One owned DLC of an Xbox PC game: an entry of ``get_xbox_pc_dlc``.
 *
 *  ``large`` DLC (over 1 GiB, or of unknown size) is offered in the install
 *  picker; the rest always installs with the game. ``state`` is the install
 *  record's (``not_installed`` before install or when never chosen).
 *  ``chosen`` is whether it is, or will be, installed. */
export interface XboxPcDlc {
  product_id: string;
  parent: string;
  title: string;
  size_bytes: number | null;
  large: boolean;
  state:
    | "not_installed"
    | "selected"
    | "partial"
    | "installed"
    | "failed"
    | "declined";
  chosen: boolean;
}

/** ``get_xbox_pc_dlc``: the game page's DLC list. ``applicable`` is false
 *  for a game that is not Xbox PC or whose DLC cannot be read. */
export interface XboxPcDlcList {
  applicable: boolean;
  installed: boolean;
  dlc: XboxPcDlc[];
}

export type XboxPcRuntimeState =
  | "missing"
  | "installing"
  | "installed"
  | "outdated"
  | "failed";

export type XboxPcAccountState =
  | "unknown"
  | "signed_out"
  | "signing_in"
  | "signed_in"
  | "mismatch"
  | "unverified"
  | "error";

/** Component (backend + runtime) install progress. ``total_bytes`` is null
 *  while the size is unknown; show an indeterminate bar then. */
export interface XboxPcRuntimeProgress {
  stage: string;
  done_bytes: number;
  total_bytes: number | null;
}

/** The Xbox PC status snapshot: the ``get_xbox_pc_status`` RPC result and
 *  the ``xbox_pc_state_changed`` event payload. It never carries a
 *  top-level ``success`` key, and never the account email. */
export interface XboxPcStatus {
  /** Whether this build offers the feature at all. Hide the section when
   *  false. */
  available: boolean;
  enabled: boolean;
  /** The notice version the user must acknowledge before enabling. */
  notice_version: number;
  notice_ack_version: number;
  /** The PC library still needs the Microsoft (xCloud) sign-in. */
  xcloud_signed_in: boolean;
  runtime: {
    state: XboxPcRuntimeState;
    version: string | null;
    /** The installed backend (`xodus-cli`, `xodus-service`) version. */
    backend_version?: string | null;
    /** The backend is usable, so the sign-in can run. It is installed ahead of
     *  the runtime, so this is true while `state` is still `installing`. */
    backend_ready?: boolean;
    /** Where the components are installed from (named in errors). */
    source_dir: string;
    progress?: XboxPcRuntimeProgress;
    error?: string;
    /** Missing runtime features, e.g. ``cloud_saves``. Shown to the user. */
    degraded: string[];
  };
  account: {
    state: XboxPcAccountState;
    gamertag?: string;
    error?: string;
    /** While `signing_in`: `device` once Microsoft confirms this device. */
    step?: string;
    /** Signed out by this run, to replace a sign-in stored in plain text. */
    reset?: boolean;
  };
  library: {
    installable: number;
    not_supported: number;
    choice: number;
    skipped: number;
    stale: boolean;
    /** Unix seconds of the last good library read, null before one. */
    last_read: number | null;
  };
}

/** One achievement (definition + this user's unlock status). */
export interface Achievement {
  key: string;
  name: string;
  description: string;
  image_unlocked: string;
  image_locked: string;
  hidden: boolean;
  unlocked: boolean;
  /** Epoch seconds the achievement was unlocked, or null if still locked. */
  unlocked_at: number | null;
  rarity?: number | null;
  /** Xbox only: the achievement's Gamerscore. */
  gamerscore?: number | null;
}

/** A game's achievements + summary (from `get_game_achievements`). */
export interface GameAchievements {
  store: StoreId;
  game_id: string;
  total: number;
  unlocked: number;
  percent: number;
  achievements: Achievement[];
}

/** Last play session's unlock summary (from `get_last_session_achievements`). */
export interface LastSessionAchievements {
  names: string[];
  unlocked: number;
  total: number;
  /** Epoch seconds the session ended. */
  at: number;
}

/** Common wrapper for every RPC method's response. */
export interface Result {
  success: boolean;
  error?: string;
}

/** Auth start/complete/logout response. */
export interface AuthResult extends Result {
  url?: string;
  token?: string;
  store: StoreId;
  /** Optional backend hint payload. Luna puts its rich connection state here
   *  under ``store_status`` (one of {@link LunaStatus}) because the coarse
   *  ``success`` flag can't tell a never-connected store from an
   *  expired-session one — the panel renders a different prompt for each
   *  (Req 10.4). Mirrors how Microsoft surfaces ``needs_2fa``. Absent for
   *  every store that only reports connected/disconnected. */
  metadata?: { store_status?: string } & Record<string, unknown>;
}

/** Install completion response. */
export interface InstallResult extends Result {
  install_path?: string;
  game_id: string;
  size_mb?: number;
  store: StoreId;
}

/** Sync run summary. */
export interface SyncResult extends Result {
  games: Game[];
  store: StoreId;
  count: number;
  duration_ms: number;
}

/** Download progress snapshot. */
export interface DownloadResult extends Result {
  progress: number;
  game_id: string;
  store: StoreId;
  queued: boolean;
}

/**
 * One entry of the `get_store_infos` payload.
 *
 * This interface used to declare `icon` and `auth_status`, **neither of
 * which the backend has ever sent** — `StoreInfo` carries `icon_asset`, and
 * auth state comes from the separate `check_store_status` route keyed by
 * `store_id`. Four fields that *were* sent went undeclared. A type that
 * matches an unread payload is still a lie, so this now mirrors the wire
 * shape exactly (audit register item 26).
 *
 * The `supports_*` / `has_*` flags are derived server-side from
 * `core/store_capabilities.py` and are the reason the frontend no longer
 * hand-maintains its own per-store lists — the audit found sixteen of those
 * with a single machine-checked pair between them. Read a capability off
 * here (see `useStoreCapability`) rather than writing a new `Set([...])`.
 */
export interface StoreInfo {
  name: StoreId;
  display_name: string;
  auth_method: string;
  icon_asset: string;
  supports_install: boolean;
  available: boolean;
  client_runs_in_prefix: boolean;
  supports_achievements: boolean;
  supports_cloud_saves: boolean;
  has_language_picker: boolean;
  has_browser_storefront: boolean;
  /** The game menu offers "Change executable…" (backend `EXE_OVERRIDE_STORES`). */
  supports_exe_override: boolean;
}

/** Capability keys carried by {@link StoreInfo}. */
export type StoreCapability =
  | "supports_install"
  | "supports_achievements"
  | "supports_cloud_saves"
  | "has_language_picker"
  | "has_browser_storefront"
  | "supports_exe_override"
  | "client_runs_in_prefix";

/**
 * Discriminator for which store a Game/Auth/Download
 * payload comes from.
 *
 * The set is closed on purpose : every backend route
 * accepting a store argument validates against this
 * union and rejects anything else. Adding a store
 * therefore requires a coordinated change in the backend's
 * store set (`bootstrap/cache_registry._STORE_CACHES`, which
 * `scripts/validate_architecture.py` checks against the
 * `stores/*` directories) and this file. See the
 * `unifideck-drift-guard` lockstep table for the rest.
 */
export type StoreId =
  | "steam"
  | "epic"
  | "gog"
  | "amazon"
  | "microsoft"
  | "ubisoft"
  | "battlenet"
  | "gamevault"
  | "itch"
  | "ea"
  // Amazon Luna cloud-gaming: a browser-session stream, like xCloud. Shares
  // the browser-games launch path (`browser` tag + `metadata["browser_url"]`),
  // but its Play control is gated on connection state (Req 10) because a Luna
  // title cannot stream without a signed-in, non-expired Amazon session.
  | "luna";

/**
 * Per-store availability + auth state, returned by
 * `check_store_status` RPC. The frontend uses it to
 * decide whether to show a Connect button, a Sync
 * button, or a re-auth prompt.
 *
 *  - `unauthenticated` : no token present
 *  - `authenticated`   : token valid, ready to sync
 *  - `error`           : token rejected by the store API
 *  - `unavailable`     : store CLI / Wine prefix missing
 */
export type StoreStatus = "connected" | "disconnected" | "expired" | "error";

/**
 * The full connection-state vocabulary the Amazon Luna backend
 * (`stores/luna/luna_store.py` `LunaStatus`) surfaces to the frontend
 * through `AuthResult.metadata.store_status`. Richer than {@link StoreStatus}
 * on purpose: the Luna QAM panel and Play control render a *different* prompt
 * for several of these (a first sign-in for `not_connected`, a
 * re-authentication for `session_expired`, a browser-install prompt for
 * `needs_browser`, a retry hint for `sync_error`), which
 * the four-value `StoreStatus` cannot express (Req 10, 11, 13).
 *
 * {@link lunaStatusToStoreStatus} collapses these onto the coarse
 * {@link StoreStatus} the shared auth-store tracks, so the generic panel row
 * keeps working while the Luna-aware controls read the precise value.
 */
export type LunaStatus =
  | "connected"
  | "not_connected"
  | "session_expired"
  | "session_unknown"
  | "needs_browser"
  | "sync_error"
  | "region_unavailable"
  | "platform_spoofing_failure"
  | "launch_failure"
  | "recovery_in_progress";

/**
 * Collapse a Luna `store_status` onto the coarse {@link StoreStatus} the
 * shared auth-store tracks:
 *  - `connected`              → `connected`  (Play enabled, Req 10.1)
 *  - `session_expired`        → `expired`    (re-auth prompt, Req 10.4)
 *  - everything else          → `disconnected` (first sign-in prompt / Play
 *                               disabled, Req 10.2/10.3). The browser-missing,
 *                               sync-error, region and in-flight states all
 *                               mean "not usably signed in to stream right
 *                               now", so they share the not-connected
 *                               affordance; the specific reason is logged
 *                               backend-side and surfaced by its own flow.
 */
export function lunaStatusToStoreStatus(status: string): StoreStatus {
  if (status === "connected") return "connected";
  if (status === "session_expired") return "expired";
  return "disconnected";
}

/**
 * How the user owns a given title. Discriminates
 * subscription games (xCloud, Game Pass) from
 * purchased ones, which matters for badge display
 * and uninstall confirmation copy.
 */
export type OwnershipType = "owned" | "subscription" | "trial";

/**
 * Tag attached to a Game by its store. Drives the
 * coloured pill rendered in `GameInfoMetadata`. Tags
 * are additive : a game can carry several at once
 * (e.g. `dlc` + `early-access`).
 */
export type GameTag =
  | "demo"
  | "addon"
  | "dlc"
  | "preorder"
  | "early_access"
  // Xbox Cloud Gaming title: a cloud stream. Selects the "Play on Cloud"
  // variant of the browser-game play section.
  | "xcloud"
  // Played in an Edge window at `browser_url`, never installed: xCloud
  // streams and itch.io HTML5 games (backend `launcher/browser_games`).
  | "browser"
  // Amazon Luna cloud-gaming title: a browser-session stream. Carried
  // alongside `browser`; drives the connection-gated Luna Play control
  // (enabled when connected, disabled + sign-in prompt when not, re-auth
  // prompt when the session expired — Req 10).
  | "luna"
  // Paid for but not yet claimed on the store's site (an itch.io bundle
  // game). The install flow opens the claim page first.
  | "claim_required"
  // A Microsoft title Unifideck installs and runs itself through its own
  // Xodus build. Present on every installed row, even with the feature
  // off. Details in `Game.xbox_pc`.
  | "xbox_pc";
