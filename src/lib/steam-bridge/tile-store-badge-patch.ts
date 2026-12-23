/**
 * Library grid-tile store badge — render each non-Steam (Unifideck)
 * shortcut's STORE logo (Epic/GOG/Amazon/Xbox/Ubisoft) in place of the
 * Steam Deck 'D' glyph on its library tile, keeping the compatibility
 * status icon ("Proton badge") next to it.
 *
 * Steam hides the Deck-compat badge for shortcuts
 * (`overview.BIsModOrShortcut() ? null : …`), so non-Steam tiles show
 * no corner badge. This patches the library-tile component so our
 * shortcuts get a badge that matches native styling.
 *
 * HOW (verified live via CEF/CDP):
 *  - The tile is the exported `We` memo (module factory source contains
 *    `LibraryItemIcons` + `BIsModOrShortcut` + `BIsMusicAlbum`). It's a
 *    `React.memo` whose `.type` (the mobx-observer render fn) is a
 *    writable own-property — we patch THAT (never the non-configurable
 *    module export). The memo object is shared across SharedJSContext +
 *    the BPM window and renders both the portrait and wide grid.
 *  - The badge component `C.$o` (factory source contains
 *    `SteamDeckCompatInfo`) renders
 *    `<div class={SteamDeckCompatInfo,…}>[ <DeckD/>, <StatusIcon/> ]</div>`.
 *    We reuse its output (so the status icon comes for free) and swap
 *    `children[0]` (the Deck 'D') for a `<StoreIcon>`.
 *  - Bottom-right placement + show-on-highlight are pure CSS keyed on the
 *    `SteamDeckCompatIcon` class (`margin-inline-start:auto`,
 *    `opacity:0` + a `:hover` rule). We pass that class (with
 *    `DeckCompat`) to `C.$o`, exactly as native does, so we inherit both.
 *
 * DOWNLOADS PAGE: Steam's Downloads rows reuse this tile, one row per
 * download, so there the badge shows only the row's own store.
 *
 * GROUPED TILES: with "Group duplicates" on, a tile stands for every copy
 * of its game, so the badge shows every store's logo (up to
 * {@link MAX_BADGE_LOGOS}, then "+N"). That includes a native Steam tile
 * representing a game also owned elsewhere: the logos join its own badge.
 *
 * BESIDE STEAM'S OWN BADGE: a native tile has one; for a shortcut we render
 * the same component ({@link officialBadge}), and Decky Metadata may add it
 * too, but only for a game its own record has a rating for. It knows this
 * device's track and the supported input, so it wins over our status icon: `tile-badge-css.ts` joins the two into one pill and hides our
 * status icon. That is CSS on siblings, because Decky Metadata may add its
 * badge after our wrapper has already returned.
 *
 * SAFETY: this only READS `BIsModOrShortcut()` (to pick which tiles to
 * decorate) and ADDS an element to the rendered output. It never writes
 * `appStore`, never proxies the overview — so launch routing (RunGame),
 * which reads the real overview, is unaffected. `StoreBadge` returns
 * `null` on any error so it can never break the grid.
 */
import {
  createElement,
  cloneElement,
  Fragment,
  type FC,
  type ReactElement,
} from "react";
import { findInReactTree } from "./react-tree";
import {
  findClassMap,
  findExportInModule,
  getBackend,
  getWebpackRequire,
  isFn,
  isMemo,
  src,
  viteModules,
} from "./steam-modules";
import { reportSurface } from "./steam-modules/health";
import { gamepadMainWindow } from "./kit";
import { StoreIcon } from "../../components/shared/StoreIcon";
import { getGroupSiblings, getStoreForApp } from "../library-filters";
import { isGroupDuplicatesEnabled } from "../group-duplicates-setting";
import { storePriorityRank } from "../game-grouping";
import { getFacet } from "../library-facets";
import { activeCompatTrack } from "../device-type";
import { overviewCompatCategory, type CompatTrack } from "./compat-packed";
import {
  BADGE_ATTR,
  LOGOS_ATTR,
  OFFICIAL_CLASS,
  ensureBadgeCss,
  downloadsFocusCss,
  removeBadgeCss,
} from "./tile-badge-css";
import type { StoreId } from "../../types/api";
import { UI, TEXT_MIN } from "../../lib/ui-colors";
import { STORE_VISUALS } from "../../types/store";

/** Minimal shape of a Steam library-tile overview we read. */
interface TileOverview {
  appid: number;
  app_type: number;
  /** Per-device compat, 2 bits per track — see `compat-packed.ts`. */
  steam_hw_compat_category_packed?: number;
  BIsModOrShortcut?: () => boolean;
}
type TileProps = { app?: TileOverview };
type TileRenderFn = (this: unknown, ...args: unknown[]) => ReactElement;
interface ReactMemoObject {
  $$typeof: symbol;
  type: TileRenderFn;
  __unifideckOrigType?: TileRenderFn;
}
/**
 * `wrappedTileType` with its self-identification brand + a durable
 * back-reference to the memo it's installed on. The brand lets install
 * detect an already-wrapped memo (across plugin reloads, where the module
 * singletons reset but the webpack memo persists); the back-reference lets
 * the wrapper recover the true original at render time without depending on
 * the mutable module-level `originalType`.
 */
interface WrappedTileFn extends TileRenderFn {
  __unifideckWrapper?: true;
  __unifideckMemo?: ReactMemoObject;
}
/** `C.$o` — the deck-compat badge. Pure fn (no hooks), safe to call. */
type DeckCompatBadgeFn = (props: {
  category: number;
  className: string;
}) => ReactElement | null;

/** Steam's own per-device badge: status icon, and on SteamOS the supported
 *  input. It reads everything from the overview. */
type SteamBadgeFn = (props: {
  display: number;
  overview: TileOverview;
  className: string;
}) => ReactElement | null;

/** `display` values {@link SteamBadgeFn} takes, by compat track. */
const TRACK_DISPLAY: Record<CompatTrack, number> = {
  deck: 1,
  steamos: 2,
  machine: 3,
  frame: 4,
};

/** `app_type` of a non-Steam shortcut. */
const SHORTCUT_APP_TYPE = 1073741824;

const SURFACE = "tile-store-badges";
const COST = "store logos on library tiles";

// ── resolved-once singletons ──────────────────────────────
let started = false;
let memoObject: ReactMemoObject | null = null;
let originalType: TileRenderFn | null = null;
let deckCompatBadge: DeckCompatBadgeFn | null = null;
/** Optional: without it a shortcut keeps our own status icon. */
let steamBadge: SteamBadgeFn | null = null;
/** Resolved obfuscated CSS classes (rotate per Steam build). */
let rowClass = ""; // LibraryItemIcons — the icon row we inject into
let deckClass = ""; // DeckCompat + SteamDeckCompatIcon — drives bottom-right + show-on-highlight
let infoClass = ""; // SteamDeckCompatInfo — the badge container (cat==0 fallback)

const warned = new Set<string>();
function warnOnce(reason: string, extra?: unknown): void {
  if (warned.has(reason)) return;
  warned.add(reason);
  console.warn(`[Unifideck TileBadge] ${reason}`, extra ?? "");
}

/**
 * The library-tile memo.
 *
 * Webpack: the memo exported by the module whose factory source holds
 * `LibraryItemIcons` + `BIsModOrShortcut` + `BIsMusicAlbum` (immune to
 * runtime patching of instantiated exports).
 * Vite: the tile is a MobX `observer` memo with no source of its own; it
 * is the memo Steam renders with `app` + `bShowFriendsAsIcons` (verified
 * live 2026-12-02: one memo).
 */
function findTileMemo(): ReactMemoObject | null {
  if (getBackend() === "vite") {
    const hit = viteModules.only(
      viteModules.renderedWith(["app", "bShowFriendsAsIcons"], {
        pick: isMemo,
      }),
    );
    return isMemo(hit?.value)
      ? (hit.value as unknown as ReactMemoObject)
      : null;
  }
  return findExportInModule(
    ["LibraryItemIcons", "BIsModOrShortcut", "BIsMusicAlbum"],
    (v): v is ReactMemoObject => isMemo(v),
  );
}

function strProp(o: unknown, key: string): string | null {
  try {
    const v = (o as Record<string, unknown>)[key];
    return typeof v === "string" ? v : null;
  } catch {
    return null;
  }
}

/** Source of {@link SteamBadgeFn}: the only function reading every track. */
function isSteamBadgeSource(source: string): boolean {
  return (
    source.length < 3000 &&
    [
      "display",
      "overview",
      "platforms",
      "className",
      "steam_deck_compat_category",
      "steam_os_compat_category",
      "steam_machine_compat_category",
    ].every((needle) => source.includes(needle))
  );
}

/** Webpack: `C.$o` + the CSS classes, in one pass over the bundle. */
function resolveBadgeRefsWebpack(): boolean {
  const req = getWebpackRequire();
  if (!req) return false;
  let iconCls: string | null = null;
  let deckCompatCls: string | null = null;
  for (const id of Object.keys(req.m)) {
    let exports: unknown;
    try {
      exports = req(id);
    } catch {
      continue;
    }
    if (!exports || typeof exports !== "object") continue;
    for (const o of [exports, (exports as { default?: unknown }).default]) {
      if (!o || typeof o !== "object") continue;
      if (!rowClass) {
        const lii = strProp(o, "LibraryItemIcons");
        const sdci = strProp(o, "SteamDeckCompatIcon");
        if (lii && sdci) {
          rowClass = lii;
          iconCls = sdci;
        }
      }
      if (!deckCompatCls) deckCompatCls = strProp(o, "DeckCompat");
      if (!infoClass) infoClass = strProp(o, "SteamDeckCompatInfo") ?? "";
    }
    if (!deckCompatBadge || !steamBadge) {
      let keys: string[] = [];
      try {
        keys = Object.keys(exports as object);
      } catch {
        keys = [];
      }
      for (const k of keys) {
        let v: unknown;
        try {
          v = (exports as Record<string, unknown>)[k];
        } catch {
          continue;
        }
        if (typeof v !== "function") continue;
        const source = src(v);
        if (
          !deckCompatBadge &&
          source.includes("SteamDeckCompatInfo") &&
          source.length < 500
        ) {
          deckCompatBadge = v as DeckCompatBadgeFn;
        } else if (!steamBadge && isSteamBadgeSource(source)) {
          steamBadge = v as SteamBadgeFn;
        }
      }
    }
    if (
      rowClass &&
      iconCls &&
      deckCompatCls &&
      infoClass &&
      deckCompatBadge &&
      steamBadge
    ) {
      break;
    }
  }
  if (!rowClass || !iconCls) return false;
  // DeckCompat + SteamDeckCompatIcon — the className native passes; the
  // SteamDeckCompatIcon part is what the CSS rule keys on for placement.
  deckClass = (deckCompatCls ? `${deckCompatCls} ` : "") + iconCls;
  return !!deckCompatBadge;
}

/**
 * Vite: Steam's native tile badge picks a per-device badge from readable
 * fields (`display == 1` → `steam_deck_compat_category`) and renders it as
 * `jsx(Badge, {className: join(DeckCompatClass, props.className),
 * category})`. Both the Deck badge and the DeckCompat class constant are
 * named in that branch and resolved in its chunk. The container class
 * (SteamDeckCompatInfo on webpack) is the class the Deck badge renders
 * itself with. Verified live 2026-12-02.
 */
function resolveBadgeRefsVite(): boolean {
  const row = findClassMap(["LibraryItemIcons", "SteamDeckCompatIcon"]);
  if (!row.LibraryItemIcons || !row.SteamDeckCompatIcon) return false;
  rowClass = row.LibraryItemIcons;
  const iconCls = row.SteamDeckCompatIcon;
  const deckBranch =
    /steam_deck_compat_category[\s\S]{0,200}?\.jsx\)\(([\w$]+),\{className:[\w$.]*\(([\w$]+),/;
  for (const c of viteModules.findBySource(
    ["steam_deck_compat_category", "steam_os_compat_category", "platforms"],
    isFn,
  )) {
    const m = deckBranch.exec(viteModules.candidateSource(c.value));
    if (!m) continue;
    const badge = viteModules.lookupName(c.unit, m[1]);
    const deckCompatCls = viteModules.lookupName(c.unit, m[2]);
    if (typeof badge !== "function" || typeof deckCompatCls !== "string") {
      continue;
    }
    deckCompatBadge = badge as DeckCompatBadgeFn;
    if (isSteamBadgeSource(viteModules.candidateSource(c.value))) {
      steamBadge = c.value as SteamBadgeFn;
    }
    deckClass = `${deckCompatCls} ${iconCls}`;
    try {
      const probe = deckCompatBadge({ category: 0, className: "" });
      const cls = (probe?.props as { className?: unknown } | undefined)
        ?.className;
      infoClass = typeof cls === "string" ? cls.trim() : "";
    } catch {
      infoClass = "";
    }
    return true;
  }
  return false;
}

/** Resolve the badge component + the CSS classes for this Steam build. */
function resolveBadgeRefs(): boolean {
  return getBackend() === "vite"
    ? resolveBadgeRefsVite()
    : resolveBadgeRefsWebpack();
}

/**
 * The injected badge. For shortcuts WITH compat data it reuses Steam's
 * own `C.$o` output (correct container + status icon) and swaps the
 * Deck-'D' (`children[0]`) for the store logo; for shortcuts without
 * compat it renders the store logo alone in a matching container. Any
 * failure returns `null` (no badge) so the tile/grid can't break.
 */
/** Two logos fit the badge box (sized by Steam for one icon) on small
 *  portrait tiles; three crowded or clipped it. */
const MAX_BADGE_LOGOS = 2;

/** Puts the pill's CSS in whichever document the badge mounted in. */
const badgeCssRef = (el: HTMLElement | null): void => {
  if (el) ensureBadgeCss(el.ownerDocument, rowClass, iconClass());
};

/** One logo, or a row of them with "+N" past {@link MAX_BADGE_LOGOS}. */
function storeLogos(stores: StoreId[]): ReactElement {
  // The logos are the only thing that names the stores, so the group
  // carries their names for screen readers.
  const label = stores
    .map((s) => STORE_VISUALS[s]?.display_name ?? s)
    .join(", ");
  if (stores.length === 1) {
    return createElement(
      "span",
      {
        "aria-label": label,
        role: "img",
        ref: badgeCssRef,
        [LOGOS_ATTR]: "",
        style: { display: "inline-flex" },
      } as Record<string, unknown>,
      createElement(StoreIcon, { store: stores[0], size: 16, color: UI.white }),
    );
  }
  const shown = stores.slice(0, MAX_BADGE_LOGOS);
  const extra = stores.length - shown.length;
  return createElement(
    "span",
    {
      "aria-label": label,
      role: "img",
      ref: badgeCssRef,
      [LOGOS_ATTR]: "",
      style: { display: "inline-flex", alignItems: "center", gap: 4 },
    } as Record<string, unknown>,
    ...shown.map((store) =>
      createElement(StoreIcon, {
        key: store,
        store,
        size: 16,
        color: UI.white,
      }),
    ),
    extra > 0
      ? createElement(
          "span",
          {
            key: "more",
            style: {
              fontSize: TEXT_MIN,
              fontWeight: 700,
              color: UI.white,
              textShadow: "0 0 2px rgba(0, 0, 0, 0.9)",
            },
          },
          `+${extra}`,
        )
      : null,
  );
}

const StoreBadge: FC<{ category: number; stores: StoreId[] }> = ({
  category,
  stores,
}) => {
  try {
    const logo = storeLogos(stores);
    if (category > 0 && deckCompatBadge) {
      const base = deckCompatBadge({ category, className: deckClass });
      if (base && base.props) {
        const kids = (base.props as { children?: unknown }).children;
        const status = Array.isArray(kids) ? kids[1] : null;
        return cloneElement(
          base,
          { [BADGE_ATTR]: stores.join(",") } as Record<string, unknown>,
          logo,
          status,
        );
      }
    }
    return createElement(
      "div",
      {
        className: `${infoClass} ${deckClass}`,
        [BADGE_ATTR]: stores.join(","),
      } as Record<string, unknown>,
      logo,
    );
  } catch {
    return null;
  }
};

/** Big Picture's current route is Steam's Downloads page. Read at render
 *  time from the main window's history; false outside Big Picture. */
function onDownloadsPage(): boolean {
  try {
    const history = (
      gamepadMainWindow() as {
        m_history?: { location?: { pathname?: string } };
      } | null
    )?.m_history;
    return (history?.location?.pathname ?? "").startsWith(DOWNLOADS_ROUTE);
  } catch {
    return false;
  }
}

const DOWNLOADS_ROUTE = "/library/downloads";

const DOWNLOADS_CSS_KEY = "unifideck-downloads-badge-css";

/** Stores to badge on a tile: every store holding the game when grouping
 *  is on and it has 2+, else the tile's own store (`ownStore`, `null` for
 *  a native Steam tile, which then keeps Steam's own badge). */
function badgeStores(
  appId: number,
  ownStore: StoreId | null,
  downloadsRow: boolean,
): StoreId[] | null {
  // Steam's Downloads page renders the same tile, one row per download.
  // Each row is one store's copy, so it shows that store alone: with the
  // group badge, two downloads of one game from two stores looked the same.
  if (downloadsRow) return ownStore ? [ownStore] : null;
  if (isGroupDuplicatesEnabled()) {
    const stores = [
      ...new Set(getGroupSiblings(appId).map((s) => s.store as StoreId)),
    ];
    if (stores.length > 1) {
      return stores.sort((a, b) => storePriorityRank(a) - storePriorityRank(b));
    }
  }
  return ownStore ? [ownStore] : null;
}

/** `SteamDeckCompatIcon`, which Steam's own badge in the row also wears:
 *  the last token of {@link deckClass}. */
function iconClass(): string {
  return deckClass.split(" ").pop() ?? "";
}

const BADGE_KEY = "unifideck-store-badge";
const OFFICIAL_KEY = "unifideck-official-badge";

/** Steam's own badge is already in the row. */
function hasSteamBadge(children: unknown[]): boolean {
  return children.some((child) => {
    const props = (
      child as { props?: { overview?: unknown; className?: unknown } } | null
    )?.props;
    return !!props?.overview && props.className === iconClass();
  });
}

/** The overview field {@link SteamBadgeFn} reads, by compat track. */
const TRACK_FIELD: Record<CompatTrack, string> = {
  deck: "steam_deck_compat_category",
  steamos: "steam_os_compat_category",
  machine: "steam_machine_compat_category",
  frame: "steam_frame_compat_category",
};

const ratedViews = new WeakMap<
  TileOverview,
  { field: string; rating: number; view: TileOverview }
>();

/** The same overview, answering `field` with `rating`. A view, so nothing
 *  is written to Steam's object; cached, so the badge gets the same props
 *  on every render. */
function withRating(
  app: TileOverview,
  field: string,
  rating: number,
): TileOverview {
  const hit = ratedViews.get(app);
  if (hit && hit.field === field && hit.rating === rating) return hit.view;
  const view = new Proxy(app, {
    get: (target, key) =>
      key === field ? rating : Reflect.get(target, key, target),
  });
  ratedViews.set(app, { field, rating, view });
  return view;
}

/** Steam's own badge for a shortcut, which Steam leaves without one. With no
 *  rating anywhere it shows Steam's "unknown" icon, as on a Steam game. */
function officialBadge(app: TileOverview): ReactElement | null {
  if (!steamBadge) return null;
  const track = activeCompatTrack();
  // Steam's bits can be empty for a game our backend has a rating for: they
  // are left to Decky Metadata where it has a record.
  const known = overviewCompatCategory(app, track)
    ? 0
    : getFacet(app.appid)?.compat_categories?.[track] ?? 0;
  return createElement(steamBadge, {
    key: OFFICIAL_KEY,
    display: TRACK_DISPLAY[track],
    overview: known > 0 ? withRating(app, TRACK_FIELD[track], known) : app,
    className: `${iconClass()} ${OFFICIAL_CLASS}`,
  });
}

/**
 * Resolve the true original tile render fn at render time. The library
 * `React.memo` is a webpack singleton that survives plugin reload, but our
 * module-level `originalType` resets to `null` on every fresh module
 * instance — so a wrapper installed by a prior instance would read a null
 * `originalType` and crash. Recover from the durable stash on the memo
 * itself first (survives reload), then the render-time `this`, then the
 * module vars. Never return the wrapper itself (would recurse). Returns
 * `null` only if nothing usable is found, in which case the caller renders
 * an empty Fragment rather than crashing the whole grid.
 */
function resolveOriginal(self: unknown): TileRenderFn | null {
  const candidates: Array<TileRenderFn | undefined> = [
    (wrappedTileType as WrappedTileFn).__unifideckMemo?.__unifideckOrigType,
    (self as ReactMemoObject | null | undefined)?.__unifideckOrigType,
    originalType ?? undefined,
    memoObject?.__unifideckOrigType,
  ];
  for (const c of candidates) {
    if (typeof c === "function" && c !== (wrappedTileType as TileRenderFn)) {
      return c;
    }
  }
  return null;
}

function wrappedTileType(this: unknown, ...args: unknown[]): ReactElement {
  const orig = resolveOriginal(this);
  if (!orig) {
    // Transient reload artifact: the wrapper is still installed on the
    // shared memo but the original can't be recovered. Render nothing for
    // this one tile — an empty Fragment is a valid element that can't trip
    // the mobx-observer render machinery — instead of throwing to Steam's
    // error boundary and taking down the entire library grid. Self-heals
    // on the next full render once install rebinds the original.
    warnOnce("original type unavailable; rendering empty tile");
    return createElement(Fragment);
  }
  const props = args[0] as TileProps | undefined;
  const app = props?.app;
  // Only READ BIsModOrShortcut, never write.
  if (!app || typeof app.BIsModOrShortcut !== "function") {
    return orig.apply(this, args);
  }
  // The type first: Decky Metadata makes BIsModOrShortcut() answer false for
  // the game whose page is open, and for about a second after leaving it,
  // which cost the tile its logos when the library came back.
  const isShortcut =
    app.app_type === SHORTCUT_APP_TYPE || app.BIsModOrShortcut();
  let ownStore: StoreId | null = null;
  if (isShortcut) {
    const store = getStoreForApp(app.appid, app.app_type);
    if (!store || store === "steam") return orig.apply(this, args);
    ownStore = store as StoreId;
  }
  // A native tile is only decorated when it stands for copies elsewhere.
  const downloadsRow = onDownloadsPage();
  const stores = badgeStores(app.appid, ownStore, downloadsRow);
  if (!stores) return orig.apply(this, args);

  let ret: ReactElement;
  try {
    ret = orig.apply(this, args);
  } catch {
    return orig.apply(this, args);
  }
  try {
    const row = findInReactTree(ret, (n) => {
      const cls = (n as { props?: { className?: unknown } })?.props?.className;
      return typeof cls === "string" && cls.includes(rowClass);
    }) as { props?: { children?: unknown } } | null;
    if (row?.props) {
      // Steam's own value for THIS device's bits, else the backend's
      // already-resolved category for our shortcut.
      const category =
        overviewCompatCategory(app, activeCompatTrack()) ||
        getFacet(app.appid)?.compat_category ||
        0;
      const badge = createElement(StoreBadge, {
        key: BADGE_KEY,
        category,
        stores,
      });
      if (downloadsRow) {
        // Rendered in the row, so it lands in the Big Picture document
        // the row lives in. One small rule per visible row.
        const css = createElement(
          "style",
          { key: DOWNLOADS_CSS_KEY },
          downloadsFocusCss(iconClass()),
        );
        const current = row.props.children;
        const list = Array.isArray(current)
          ? current
          : current != null
          ? [current]
          : [];
        if (
          !list.some(
            (c) => (c as { key?: unknown } | null)?.key === DOWNLOADS_CSS_KEY,
          )
        ) {
          row.props.children = [...list, css];
        }
      }
      const kids = row.props.children;
      const list = Array.isArray(kids) ? kids : kids != null ? [kids] : [];
      const has = (key: string): boolean =>
        list.some((c) => (c as { key?: unknown } | null)?.key === key);
      if (!has(BADGE_KEY)) list.push(badge);
      if (isShortcut && !has(OFFICIAL_KEY) && !hasSteamBadge(list)) {
        const official = officialBadge(app);
        if (official) list.push(official);
      }
      row.props.children = list;
    }
  } catch (e) {
    warnOnce("inject failed", e);
  }
  return ret;
}

/**
 * Install the patch at boot (before the grid first mounts — `React.memo`
 * caches the resolved inner fn on already-mounted fibers, so boot-time
 * install avoids forced remounts). Returns a disposer. Degrades to a
 * no-op (grid untouched) if the tile component or classes can't be
 * resolved on this Steam build.
 */
export function startTileStoreBadgePatch(): () => void {
  if (started) return stopTileStoreBadgePatch;
  started = true;
  const off = (detail: string): (() => void) => {
    reportSurface(SURFACE, "off", { detail, cost: COST });
    started = false;
    return () => {};
  };
  try {
    if (!getBackend()) return off("Steam module system");
    const memo = findTileMemo();
    if (!memo) return off("library tile component");
    if (!resolveBadgeRefs()) return off("deck-compat badge / tile classes");
    memoObject = memo;
    // Recover the true original. `memo` is a webpack singleton that
    // survives plugin reload, so on re-inject a prior module instance's
    // wrapper may already sit in `memo.type` with the durable stash on
    // `__unifideckOrigType`. Prefer the stash; never treat our own wrapper
    // as the original (would recurse). If `memo.type` is a stale wrapper
    // with no stash to recover from, we can't safely unwrap it — leave it
    // and bail rather than double-wrapping or stashing the wrapper.
    const currentType = memo.type as WrappedTileFn;
    if (typeof memo.__unifideckOrigType === "function") {
      originalType = memo.__unifideckOrigType;
    } else if (!currentType.__unifideckWrapper) {
      originalType = memo.type;
    } else {
      warnOnce("stale wrapper without recoverable original; leaving as-is");
      // Rebind this module's back-reference so the live (stale) wrapper's
      // resolver can still find whatever original a later install stashes.
      (wrappedTileType as WrappedTileFn).__unifideckMemo = memo;
      started = false;
      return () => {};
    }
    memo.__unifideckOrigType = originalType;
    const wrapper = wrappedTileType as WrappedTileFn;
    wrapper.__unifideckWrapper = true;
    wrapper.__unifideckMemo = memo;
    memo.type = wrappedTileType;
    reportSurface(SURFACE, "ok");
    console.log("[Unifideck] Tile store-badge patch active");
  } catch (e) {
    console.error("[Unifideck] tile store-badge patch install failed:", e);
    return off(`install threw: ${String(e)}`);
  }
  return stopTileStoreBadgePatch;
}

export function stopTileStoreBadgePatch(): void {
  if (!started) return;
  const memo = memoObject;
  const orig = originalType;
  // Reset the module singletons first — teardown must be idempotent and a
  // second call must not re-enter this body.
  memoObject = null;
  originalType = null;
  started = false;
  removeBadgeCss();
  if (!memo || !orig) return;
  try {
    // Only restore OUR wrapper (never clobber a foreign patch that may have
    // been layered on since install).
    if (memo.type === (wrappedTileType as TileRenderFn)) {
      memo.type = orig;
    }
    // Delete the recovery stash ONLY once the live slot is confirmed
    // unwrapped. If the restore above threw or silently didn't take (e.g.
    // `.type` became non-writable on a newer Steam build), leave
    // `__unifideckOrigType` in place so the still-live wrapper's resolver
    // can recover the original next render and a later install can rebind.
    if (memo.type !== (wrappedTileType as TileRenderFn)) {
      delete memo.__unifideckOrigType;
    }
  } catch (e) {
    console.warn("[Unifideck TileBadge] unpatch failed:", e);
  }
}
