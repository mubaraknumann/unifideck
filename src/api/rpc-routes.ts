/**
 * RPC route registry — single source of truth.
 *
 * Every route in this table is registered on one of the RPC
 * mixins in ``py_modules/unifideck/rpc/mixins/``.
 *
 * Components import these constants so a backend rename is a
 * one-file change on the TS side ; raw string method names
 * never appear elsewhere.
 *
 * A route with no component referencing its constant is dead
 * on both sides — ``scripts/validate_architecture.py`` fails
 * the build on one. Deleting a backend RPC means deleting its
 * row here in the same change.
 */
export const rpcRoutes = {
  // Store + auth (StoreRPCMixin)
  storeAuth: "store_auth",
  connectGamevault: "connect_gamevault",
  connectGamevaultLocal: "connect_gamevault_local",
  checkStoreStatus: "check_store_status",
  getStoreInfos: "get_store_infos",
  clearStoreAuths: "clear_store_auths",
  prepareStoreWebSession: "prepare_store_web_session",
  // Edge prereq (EdgeRPCMixin)
  installEdge: "install_edge",
  browserInstalled: "browser_installed",
  // Xbox PC titles through our own Xodus build (XboxPcRPCMixin). Every
  // status route answers with the `XboxPcStatus` snapshot.
  getXboxPcStatus: "get_xbox_pc_status",
  refreshXboxPcStatus: "refresh_xbox_pc_status",
  setXboxPcEnabled: "set_xbox_pc_enabled",
  installXboxPcRuntime: "install_xbox_pc_runtime",
  startXboxPcSignIn: "start_xbox_pc_sign_in",
  cancelXboxPcSignIn: "cancel_xbox_pc_sign_in",
  repairXboxPcGame: "repair_xbox_pc_game",
  getXboxPcSaveStatus: "get_xbox_pc_save_status",
  getXboxPcDlc: "get_xbox_pc_dlc",
  setXboxPcDlc: "set_xbox_pc_dlc",
  installXboxPcDlc: "install_xbox_pc_dlc",
  getUninstallSaveWarning: "get_uninstall_save_warning",
  // Auth-shortcut context (AuthShortcutsRPCMixin)
  getEpicAuthShortcutContext: "get_epic_auth_shortcut_context",
  getGogAuthShortcutContext: "get_gog_auth_shortcut_context",
  getAmazonAuthShortcutContext: "get_amazon_auth_shortcut_context",
  getMicrosoftAuthShortcutContext: "get_microsoft_auth_shortcut_context",
  getUbisoftAuthShortcutContext: "get_ubisoft_auth_shortcut_context",
  getBattlenetAuthShortcutContext: "get_battlenet_auth_shortcut_context",
  getItchAuthShortcutContext: "get_itch_auth_shortcut_context",
  getEaAuthShortcutContext: "get_ea_auth_shortcut_context",
  getCompatToolForGame: "get_compat_tool_for_game",
  // Library sync (SyncRPCMixin)
  syncLibraries: "sync_libraries",
  forceSyncLibraries: "force_sync_libraries",
  syncStoreLibraries: "sync_store_libraries",
  resyncStoreArtwork: "resync_store_artwork",
  cancelSync: "cancel_sync",
  requestAuthSync: "request_auth_sync",
  getSyncProgress: "get_sync_progress",
  getAllUnifideckGames: "get_all_unifideck_games",
  getGameSizeBytes: "get_game_size_bytes",
  getInstalledDiskInfo: "get_installed_disk_info",
  updateSteamOwnedTitles: "update_steam_owned_titles",
  setActiveSteamUser: "set_active_steam_user",
  // Orphaned-shortcut sweep — boot-time cleanup (CleanupRPCMixin)
  scanOrphanedShortcuts: "scan_orphaned_shortcuts",
  // Which shortcuts Steam has loaded (CleanupRPCMixin)
  confirmLiveShortcuts: "confirm_live_shortcuts",
  // Downloads (DownloadRPCMixin)
  installGame: "install_game",
  uninstallGame: "uninstall_game",
  cancelDownload: "cancel_download",
  getDownloadQueue: "get_download_queue",
  clearDownloadHistory: "clear_download_history",
  pauseDownload: "pause_download",
  resumeDownload: "resume_download",
  setDownloadPaused: "set_download_paused",
  setDownloadQueueIndex: "set_download_queue_index",
  getAvailableUpdates: "get_available_updates",
  updateGame: "update_game",
  // A game paid for but not yet claimed (itch.io bundles): arm the claim
  // page before the shop window opens, check the claim once it closes.
  beginStoreClaim: "begin_store_claim",
  finishStoreClaim: "finish_store_claim",
  // A game that needs an Easy Anti-Cheat Linux v2 host: can this
  // machine run it? Asked before the download starts.
  getAnticheatStatus: "get_anticheat_status",
  // Optional components (Epic Selective Downloads extras): the choices and
  // the last pick, and saving the pick before the install reads it.
  getInstallComponents: "get_install_components",
  setInstallComponents: "set_install_components",
  // Owned Epic/GOG DLC: the choices and the last pick, and saving the pick
  // that every install, repair and update then reads.
  getInstallDlc: "get_install_dlc",
  setInstallDlc: "set_install_dlc",
  // Game info / metadata (StoreRPCMixin)
  getGameInfo: "get_game_info",
  getGameMetadataDisplay: "get_game_metadata_display",
  getStorageLocations: "get_storage_locations",
  getGogGameLanguages: "get_gog_game_languages",
  getInstallLanguages: "get_install_languages",
  getProtondbCache: "get_protondb_cache",
  // Library facets — per-shortcut enrichment for native Sort/Filters
  // + shortcut-keyed Great-on-Deck compat (LibraryFacetsRPCMixin)
  getOverviewEnrichment: "get_overview_enrichment",
  // Steam Store "already owned elsewhere" ribbon (StoreOwnershipRPCMixin)
  showStoreOwnership: "show_store_ownership",
  // Steam Store spoofing (StoreRPCMixin)
  getRealSteamAppidMappings: "get_real_steam_appid_mappings",
  getSteamMetadataCache: "get_steam_metadata_cache",
  // Store sign-out (StoreSignOutRPCMixin)
  getStoreSignOutInfo: "get_store_sign_out_info",
  signOutStore: "sign_out_store",
  cleanUpSignedOutStores: "clean_up_signed_out_stores",
  // Library cleanup (SyncRPCMixin)
  performFullCleanup: "perform_full_cleanup",
  // UI helpers (UIRPCMixin)
  setLanguagePreference: "set_language_preference",
  getLanguagePreference: "get_language_preference",
  getDeviceType: "get_device_type",
  setDefaultStorageLocation: "set_default_storage_location",
  setCustomInstallPath: "set_custom_install_path",
  listDirectory: "list_directory",
  createDirectory: "create_directory",
  getBrowseableDevices: "get_browseable_devices",
  // Playtime (PlaytimeRPCMixin)
  notifyGameLaunched: "notify_game_launched",
  notifyGameStopped: "notify_game_stopped",
  // Circuit-breaker surface (audit register item 4a). These three were
  // implemented with no frontend caller: after three failed launches the
  // user got a flicker, no message, and no way to reset short of waiting
  // out the window.
  getLaunchFailures: "get_launch_failures",
  clearLaunchFailures: "clear_launch_failures",
  armCircuitBypass: "arm_circuit_bypass",
  // Battle.net launch popup: installed versions of a tile.
  getBattlenetLaunchChoices: "get_battlenet_launch_choices",
  setBattlenetLaunchChoice: "set_battlenet_launch_choice",
  getPlaytime: "get_playtime",
  // Action dispatcher (ActionRPCMixin) — bidirectional bridge
  dispatchUnifideckAction: "dispatch_unifideck_action",
  // Manual cloud-save status / pull / push (CloudSaveRPCMixin)
  getCloudSaveStatus: "get_cloud_save_status",
  cloudSavePull: "cloud_save_pull",
  cloudSavePush: "cloud_save_push",
  setGameSavePath: "set_game_save_path",
  // Launch executable override (ExecutableRPCMixin)
  listGameExecutables: "list_game_executables",
  setGameExecutable: "set_game_executable",
  resetGameExecutable: "reset_game_executable",
  // Achievements (AchievementsRPCMixin) — GOG/Epic/Xbox display + last-session summary
  getGameAchievements: "get_game_achievements",
  getLastSessionAchievements: "get_last_session_achievements",
  // Observability (ObservabilityRPCMixin) — event bridge + support bundle
  subscribeReplay: "subscribe_replay",
  getLauncherToasts: "get_launcher_toasts",
  captureLogs: "capture_logs",
  // Account switch + migration (AccountRPCMixin)
  checkAccountSwitch: "check_account_switch",
  migrateAccountData: "migrate_account_data",
  // Plugin or Unifideck app (HostRPCMixin)
  getHostState: "get_host_state",
  switchToPlugin: "switch_to_plugin",
  getAppOffer: "get_app_offer",
  switchToApp: "switch_to_app",
  getAppInstallStatus: "get_app_install_status",
  // Plugin self-update (UpdaterRPCMixin)
  checkPluginUpdate: "check_plugin_update",
  getAvailableVersions: "get_available_versions",
  forceCheckPluginUpdate: "force_check_plugin_update",
  forceGetAvailableVersions: "force_get_available_versions",
  logUpdateEvent: "log_update_event",
} as const;

/**
 * String key identifying an RPC route. Always
 * derived from `rpcRoutes` so renaming a backend
 * method causes a TypeScript error here, not a
 * runtime 404.
 */
export type RouteName = (typeof rpcRoutes)[keyof typeof rpcRoutes];

/** Defensive predicate — used by tests and the RPC wrapper
 *  to detect typos when dynamically composing route names. */
export function isKnownRoute(name: string): name is RouteName {
  for (const v of Object.values(rpcRoutes)) {
    if (v === name) return true;
  }
  return false;
}

/** Backend action verbs accepted by `dispatch_unifideck_action`.
 *  The URI form is `unifideck://<verb>[/arg1/arg2...]`. */
export const ActionVerbs = {
  AUTH: "auth",
  RETRY_SYNC: "retry-sync",
  REFRESH_LIBRARY: "refresh-library",
  REFRESH_ALL_LIBRARIES: "refresh-all-libraries",
} as const;

/**
 * Verb accepted by the generic `store_auth` RPC.
 * Replaces the 14 per-store auth methods of the
 * current architecture with a single dispatcher.
 */
export type ActionVerb = (typeof ActionVerbs)[keyof typeof ActionVerbs];
