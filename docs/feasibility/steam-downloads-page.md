# Steam's Downloads page: injecting our downloads

Status: **feasible, not built.** A proof of concept rendered inside Steam's own Downloads page on 2026-12-02. This note is everything needed to pick it up.

Measured on the dev Deck: Steam client beta `1795567705`, steamui changelist `11272995` (a Vite build), Decky Loader `v4.0.0-pre1`. Re-check identifiers on the build you work on; every name below that looks minified (`tQ`, `xUr`) is per-build and only illustrative.

## What the user would get

Unifideck downloads (Epic, GOG, Amazon, Ubisoft, …) listed on Steam's Downloads page (`Library → Downloads`, route `/library/downloads`). They would sit next to Steam's own downloads, in Steam's styling, instead of only in our Quick Access panel.

## Why it was not possible before

1. **The page is not a top-level route.** It renders inside the `/library` route, so Decky's `routerHook.addPatch` (top-level routes only) cannot reach it.
2. **Its components were not reachable.** Patching an inner component needs the component object itself. Webpack builds exported few of them, and none of our lookups targeted this page.
3. **Its data is Steam's download store.** The page draws Steam's download queue, which never holds our app ids (see `native-app-details.md`, "Download progress bar").

On Vite builds with Decky v4, (2) is solved: every top-level value of every loaded chunk is readable through `window.DFLModules.moduleScopes`, unexported components included. (1) no longer matters: we patch the page's component, not its route. (3) is a design choice (below).

## The page, as measured

| Part | How to find it | What it is |
|---|---|---|
| **Page** | A class component whose own source (class plus prototype methods) holds `RegisterForDownloadItemsUpdate` and `mapSectionItems` | `DownloadList`. State `mapSectionItems` is a `Map<section, items>`. It subscribes to Steam's downloads store in `componentDidMount` and renders a jump bar plus one section per index. |
| **Sections** | Rendered by the page as `jsx(Section, {eSection, items, storage, bIsDroppable, nStartIndex, onItemClick, onItemFocus, bInGamepadUI})`. The inner class's source holds `DownloadListSection_` (its collapse-state storage key) | Index 0 = the active download hero, 1 = Up Next, 2 = Scheduled, 3 = Unscheduled, 4 = Completed. Titles: `#Downloads_Section_{Active,Current,Scheduled,NotQueued,Completed}` (a small function maps index → token). |
| **Rows** | The section maps `items` to `{item, app: appStore.GetAppOverviewByAppID(item.appid), index, section, autoFocus}` and renders a row per item | Row pieces are plain function components: image, name, status, size, and the action button that calls `SteamClient.Downloads.*`. |
| **Store** | The `vj` singleton in the page source: `RegisterForDownloadItemsUpdate`, `CurrentViewingRemoteClientID`, `BIsViewingLocalClient`, `RemoteClients` | Steam's DownloadsStore. |

Render outline (abridged from the page's `render()`):

```
<Focusable root>
  <DragDropContext>
    <div header>  Section(eSection 0, items = first "current" item)   ← the big hero
    <jump bar: one entry per non-empty section>
    for e in 1..4: Section(eSection e, items = GetFilteredSectionItems(e))
```

## Proof of concept

This is what was run (a steam-debug `inject js`; full script in this session's scratchpad as `dl-poc.js`):

1. Scan `DFLModules.moduleScopes` for the page class (needles above).
2. Wrap `Page.prototype.render`: call the original, return `Fragment(ourElement, original)`.
3. **Remount the page** (navigate to `/library/home`, then back to `/library/downloads`). Wrapping the prototype only affects instances created afterwards, so it has to be installed before the page mounts, or the page has to be revisited.
4. The element rendered at the top of Steam's Downloads page, Steam's page rendered normally beneath it, and removing the wrapper restored it (screenshot taken, then reverted).

## Recommended design

**Render our own section; never put our items into Steam's store.**

- Do NOT inject items into `mapSectionItems` or the downloads store. Steam's rows act on the item's app id through `SteamClient.Downloads.*` (pause, remove, reorder). For a shortcut that is at best a no-op, and at worst it touches launch or queue state. That is the identity-spoofing failure class in CLAUDE.md rule 9 and in memory `appstore-patch-must-not-substitute-identity`.
- Wrap the page's `render` (same reload-safe scheme as `slot-patch.ts`: stash the original on the prototype, brand the wrapper). Insert **one "Unifideck" section** after the header block or before section 1, as a sibling in the returned tree. Find the insertion point by structure (the element whose children include the Section elements), not by position.
- Our section renders our rows from existing data and actions:
  - data: `DownloadContext` / `useDownloads()` (backend `get_download_queue` plus the `download_*` events on the event bus);
  - actions: the same cancel/pause handlers as the QAM downloads tab;
  - markup: reuse `src/components/downloads/DownloadProgressRow.tsx` or `DownloadItemRow.tsx` where they fit;
  - style: Steam's own section and row classes, through `findClassMap` and the class table. The section header and row classes are in the generated table (look the keys up in `scripts/steam_classes/tables/<CL>.json`).
- Controller focus: our rows must be `Focusable`s in the page's focus tree, so D-pad navigation flows from Steam's sections into ours. Check this on device; it is the most likely rough edge.
- Install at boot (before the page first mounts), like the tabbed-page patch. The `once`-style boot install in `startNativeAppDetails` is the model. Report it as a surface (`reportSurface("downloads-page", …)`) with cost "Unifideck downloads on Steam's Downloads page".
- **Webpack builds:** the same needles exist on the last webpack build (SteamTracking CL 11229305: `RegisterForDownloadItemsUpdate` and `mapSectionItems` both in `sp.js`), so `findExportInModule(["RegisterForDownloadItemsUpdate", "mapSectionItems"], isClassComponent)` should find it there. That holds only if the class is a module export, which is not verified on a running webpack client.

## Open questions

1. Is the page class wrapped by a MobX `observer`? mobx-react defines a non-configurable per-instance `render` on first paint (see `frontend-patching.md`). The prototype wrap worked in the POC, but confirm our wrapper still runs on re-renders after a store update, not only on the first paint.
2. Desktop (non-Gaming-Mode) Steam uses the same page with `bInGamepadUI=false`. Decide whether we show there too.
3. Remote clients: the page can show another device's downloads (`!vj.BIsViewingLocalClient`). Hide our section in that case.
4. The empty state: when Steam's queue is empty but ours is not, Steam shows "There are no downloads in the queue". Consider hiding that line while ours is non-empty.

## Tests to add with the feature

- `fixtures.test.ts` already asserts the page class is found uniquely on the captured build ("finds Steam's Downloads page class").
- Add a step to `scripts/e2e/ui-surfaces.mjs`: navigate to `/library/downloads` and assert our section's marker (e.g. `[data-unifideck-downloads]`) and a screenshot.
- Unit-test the insertion helper against the render outline above (a fake element tree).
