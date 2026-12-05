# Steam's download experience: our downloads as Steam rows

Status: **built** (`src/lib/steam-bridge/steam-downloads/`, backend `services/download/queue_control.py`, `progress_apply.py`, `disk_progress.py`). Proven on the dev Deck: Steam client beta, steamui changelist `11272995` (a Vite build), Decky Loader `v4.0.0-pre1`, Gaming Mode UI. The webpack stable client has not been run yet.

Every name below that looks minified (`vj`, `XZ`) is per-build and only illustrative.

## What the user gets

Unifideck downloads (Epic, GOG, Amazon, Ubisoft, …) appear everywhere Steam shows its own downloads, drawn by Steam's own components:

- the Downloads page (`Library → Downloads`): the hero with art, Network / Peak / Disk usage, the speed graph, the download and install bars, the ETA and the pause button; Up Next; Unscheduled; Completed with Clear All;
- the download indicator in the top bar, between Settings and Notifications;
- the footer hint ("Pause download" / "Resume download");
- the game page's download bar under the action button.

Steam's buttons work on our rows: pause / resume, pause all, start now, queue, drag to reorder, remove, clear. A finished install or update shows a toast once the game is ready to play (after its prefix setup).

## Why it was not possible before

Until the Vite builds of Steam's UI and Decky Loader v4, all three of these blocked it:

1. **The page is not a top-level route.** It renders inside the `/library` route, so Decky's `routerHook.addPatch` (top-level routes only) cannot reach it.
2. **Its components and its store were not reachable.** Patching an inner component, or Steam's downloads store, needs the object itself. Webpack builds exported few of them, and none of our lookups targeted this page.
3. **Its data is Steam's download store.** The page draws Steam's download queue, which never holds our app ids (see `native-app-details.md`, "Download progress bar"). Putting our app ids into it looked like the identity-spoofing failure in CLAUDE.md rule 9: Steam's rows act on the item's app id through `SteamClient.Downloads.*` (pause, remove, reorder), which for a shortcut is at best a no-op and at worst touches launch or queue state.

What changed:

- On Vite builds with Decky v4, every top-level value of every loaded chunk is readable through `window.DFLModules.moduleScopes`, unexported components and store singletons included. That solved (2), and (1) stopped mattering: we no longer patch a route.
- (3) turned out to be a seam, not a wall. Every surface reads three plain maps (below), so our rows can be merged into Steam's data without registering anything with Steam. Every `SteamClient.Downloads.*` call that carries one of our app ids is answered by our backend before it reaches Steam's native side. The identity rule holds: our rows use our own shortcut's app id, never another app's, and Steam's native queue never sees it.

## History

- **2026-12-02, first proof of concept.** A `steam-debug` injection wrapped the page class's `render` (found by `RegisterForDownloadItemsUpdate` + `mapSectionItems` in its own source) and prepended an element, after a remount. That proved (1) and (2) solved and recommended rendering an "own Unifideck section", never touching Steam's store.
- **2026-12-02, real-rows proof of concept.** The user asked for the same experience as Steam's own downloads, not a separate section. A second injection gave the store's three maps their own `set` and fed a fake item: it rendered in the hero, Up Next, Completed, the top-bar indicator, the footer and the game page, with Steam's own components. Steam's buttons were captured (table below), and none of our calls reached Steam natively. That design was built.
- **2026-12-02, built and tested on device.** Findings from the device runs are recorded in "Rules the feed follows", "Backend controls" and "Disk progress" below (a status name Steam did not know crashed the whole page; Epic reports no bytes; resumed CLIs report the remaining work only; disk progress needed measuring).

## How it works

Steam's downloads store (a MobX singleton) registers `OnDownloadItems` / `OnDownloadOverview` with `SteamClient.Downloads` at Steam boot, so wrapping those methods later changes nothing. Every write lands in three per-client maps, though, and every surface reads them:

| Map | Holds | Feeds |
|---|---|---|
| `m_DownloadItems` | one row per app: `appid`, `active`, `paused`, `completed`, `queue_index`, `deferred_time`, `buildid`, `update_type_info[3].progress[7]` | every section, the game-page bar |
| `m_DownloadOverview` | the active download: `update_appid`, `update_state`, `paused`, rates, `progress[7]`, percent, ETA | the hero, the top-bar indicator, the footer hint |
| `m_DownloadHistory` | speed samples `{appid, rt_sample_time, network_bytes_per_second, disc_bytes_per_second, is_upload}` | the speed graph |

Key `"0"` is the local client. `store-shim.ts` gives each map its own `set`. For key `"0"` it stores Steam's value merged with ours (`feed.ts`) and remembers Steam's value, so ours can be re-merged when our queue changes. Other keys (remote clients) pass through. The store is found by the needles `RegisterForDownloadItemsUpdate` + `m_DownloadItems` (`findExportInModule`, both build types).

`actions-shim.ts` wraps each `SteamClient.Downloads.*` method. A call that carries one of our appids is answered by our backend and never reaches Steam. A call for Steam's own rows passes through, with the queue index translated past our rows. Any other non-Steam shortcut appid is dropped. Calls measured on the client:

| Steam control | Call | Ours |
|---|---|---|
| hero pause / resume | `EnableAllDownloads(enable, clientId)` | pause-all on both queues (`set_download_paused`) |
| row download icon | `ResumeAppUpdate(appid, clientId)` | start now (`resume_download`, `start_now`) |
| queue an unscheduled row | `QueueAppUpdate(appid, clientId)` | `resume_download` |
| row X / Clear All | `RemoveFromDownloadList(appid, clientId)` | `cancel_download`, or `clear_download_history` for a completed row |
| drag | `SetQueueIndex(appid, index, clientId)` | `set_download_queue_index`; index 0 = start now, -1 = pause |
| pause one | `PauseAppUpdate(appid, clientId)` | `pause_download` |

## Rules the feed follows

- **The hero is the head of the queue.** The page draws `QueuedTransfers[0]` as the hero, with stats from the overview. Steam keeps it while it is actively downloading. A running download of ours takes it when Steam is idle or paused (Steam's queue shifts down one).
- **Queue order** is [our hero] + Steam's queue + our queue. Our rows never sit between Steam's.
- **`update_state` must be one Steam's hero table knows:** `None`, `Starting`, `Validating`, `Preallocating`, `Downloading`, `Updating`, `Preloading`, `Patching`, `Unpacking`, `Installing`, `Verifying`, `Finalizing`, `Stopping`, `Transferring`, `Hosting`, `WaitingForPrevious` or `Paused`. Any other string (we sent `"Committing"` once) throws in `XZ[state].network` and takes down the whole Downloads page. `feed.test.ts` pins every phase to this list.
- **Completed rows carry `buildid` 0.** `UpdateRecentlyCompleted` skips build 0, so Steam never saves our shortcut appids into its own machine storage. The Completed section reads `CompletedTransfers` (items with `completed: true`), not `RecentlyCompleted`.
- **Rates read 0 outside the transfer phases.** The backend's last rate stays on the item during prefix setup.
- Our paused items are Unscheduled (`queue_index` -1).

## Backend controls

`DownloadService` gained (`queue_control.py`):

- `pause`: a pending item becomes `paused` and the worker skips it. A running install is cancelled the same way a cancel would be, but goes back to the queue head instead of into history. Only for `PAUSABLE_STORES` (Epic, GOG, Amazon, EA, Xbox PC), whose cancel keeps the partial data and whose CLI picks it up again (legendary `.resume`, gogdl `.gogdl-resume`, maxima `.maxima-files`, Xodus's journal; nile re-verifies and skips good files). itch and GameVault delete their partial data on cancel, so they cannot pause, and neither can vendor-client installs or a game in its prefix setup (`can_pause` in the payload).
- `resume` (`start_now` also takes the slot: the running download steps back to the queue head; without it a paused item goes to the end of the queue, as Steam's "queue" does); `pause_all` / `resume_all` (persisted in `download_state.json`); `move`.
- After a resume, legendary and gogdl report progress over the **remaining** work only (measured: paused at 19.2 % and 18.6 %, first report after resume 3.9 % and 5.6 %). For `RESUME_REPORTS_REMAINING_STORES` the pause records where the install stood, and `progress_apply.py` re-bases later reports onto it, so Steam's bar never jumps back.
- Queued items carry their known size (`required_bytes`) in `total_bytes`, so their row shows a size like Steam's.

## Disk progress ("Installing files", "Disk usage")

Steam's hero has two bars. "Downloading data" reads the Download stage's bytes. "Installing files" reads `overall_percent_complete`, which Steam means as the share of the game written to disk. The store CLIs report download progress only, so disk progress is measured (`disk_progress.py`):

- each store reports, in its progress dicts, the game's real install folder (`install_dir`) and, when it knows it, the finished install's on-disk size (`install_total_bytes`);
- every 2 s while the install runs, the worker reads the folder's **allocated** size (`dir_allocated_bytes`: holes in a sparse file are not progress). `disk_percent` = that size over the expected size; `disk_mbps` = its growth rate;
- it counts what is on disk, so it stays right across a pause and resume, and it never counts another game's prefix setup or a second install;
- unknown folder or size, or an update (the folder already holds the whole game): `disk_percent` is null and the bar falls back to the download percentage.

The first version summed `wchar` over every process the plugin spawned. It mixed prefix setups and other installs into one number, and it missed GameVault, which writes inside the plugin process. It was replaced.

## Reserved disk space

Steam preallocates a game's files before downloading, so nothing can take the space mid-install. The store CLIs we bundle write files as they go, so the space is held for them (`space_reserve.py`):

- one reservation file per running install, next to the game (`.unifideck-reserved-<store>_<id>` in the base folder), made with `fallocate(2)` mode 0: the blocks are taken without writing. Where the filesystem cannot allocate, nothing is reserved (no slow zero-filling);
- **made only once the CLI has started writing.** legendary, gogdl and maxima compare free space with the game's size before they start; a reservation made earlier would count as used space to them and they would refuse a game that fits. They do not check again afterwards. Together that gives Steam's behaviour: an early "not enough space", then space guaranteed for the rest of the install;
- sized to what is still missing minus 1 GiB of headroom, shrunk on every disk sample (the headroom is what the CLI writes into between samples); dropped once under 256 MiB;
- released on completion, failure, cancel and pause (unlike Steam, which keeps a paused game's space);
- recorded in `download_reservations.json`; a start after a crash deletes what was left.

Measured on device (Arranger, 8.42 GB on disk): 7.26 GB held right after the first bytes landed, shrinking every few seconds to 0 near the end; free space afterwards identical to before.

## Tests

- `src/lib/steam-bridge/steam-downloads/*.test.ts`: the feed (hero rules, order, sections, stages, states, rates, graph), routing (every Steam call, index translation, remote clients), both shims against fakes with the measured shapes (merge, remote passthrough, dispose, reload without dispose).
- `fixtures.test.ts`: the store is found once on the captured Vite build.
- `tests/unit/test_download_queue_control.py`, `test_download_disk_progress.py`, `test_download_ready_toast.py`, `test_install_target_keys.py`, `test_download_space_reserve.py`.
- On device: `scripts/e2e/steam-downloads.mjs` installs four real games and drives every Steam control through `SteamClient.Downloads`, asserting our queue and Steam's store after each step. `scripts/e2e/ui-surfaces.mjs` checks the surface reports `ok`.

## Open

1. **Webpack stable client:** not run yet. Re-run both e2e scripts there and capture a fixture.
2. **Desktop (non-Gaming-Mode) Steam UI:** same store; not run yet.
3. **Failed downloads** are not shown on Steam's page (the toast and our QAM tab cover them). Steam marks a failed row with a non-zero `update_result`; mapping our error codes to Steam's result codes is unverified.
4. The QAM tab labels a paused item "Download Queued" until a "Paused" string is translated.
5. A shortcut without an icon shows a blank square in the top-bar indicator.
