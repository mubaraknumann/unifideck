/**
 * Steam's own presentational parts, reused with our data.
 *
 * Each is found by shape (strings in its source, or its export's form),
 * resolved once, and `null` when this Steam build has moved it. Callers
 * drop only that one piece when a part is missing; nothing here throws.
 *
 * Verified live 2026-11-02:
 *  - Section: `AppDetailsSection` (label, highlight, children) — the
 *    wrapper every Your stuff / Activity section uses.
 *  - Feature row: `{overview, feature}` → one icon + name row of Steam's
 *    features list; decides from `overview.BHasStoreCategory(...)`.
 *  - Feature ids: the order Steam's own Game info lists them in, read from
 *    its source (`feature:<mod>.<key>`).
 *  - Compat: Steam's Deck / SteamOS category label and icon helpers.
 *  - Collections: the store, tile, grid, grid cell and scroll-container
 *    hook Steam's Game info uses for "Found in these collections".
 */
import type { ComponentType } from "react";
import {
  findExportInModule,
  getBackend,
  getWebpackRequire,
  hasNeedle,
  isClassComponent,
  isMemo,
  viteModules,
} from "../steam-modules";
import { componentsRenderedWith, jsxCalls } from "../steam-modules/jsx-calls";
import { reportSurface } from "../steam-modules/health";

type AnyComponent = ComponentType<Record<string, unknown>>;

const isVite = () => getBackend() === "vite";

/**
 * Resolve a Steam part once, on first use, and report it as a surface
 * (`native-part:<name>`): "ok", or "off" with what the user loses.
 */
function once<T>(
  name: string,
  cost: string,
  resolve: () => T | null,
): () => T | null {
  let done = false;
  let value: T | null = null;
  return () => {
    if (!done) {
      done = true;
      let error: unknown;
      try {
        value = resolve();
      } catch (e) {
        error = e;
        value = null;
      }
      reportSurface(`native-part:${name}`, value == null ? "off" : "ok", {
        ...(value == null
          ? { cost, detail: error ? `${name} (${String(error)})` : name }
          : {}),
      });
    }
    return value;
  };
}

function isFn(v: unknown): v is (...a: unknown[]) => unknown {
  return typeof v === "function";
}

function src(v: unknown): string {
  try {
    return String(v);
  } catch {
    return "";
  }
}

/** All function exports of the first module whose source holds `needle`. */
function functionsOfModule(
  needle: string,
): Array<(...a: unknown[]) => unknown> {
  const req = getWebpackRequire();
  if (!req) return [];
  for (const id of Object.keys(req.m)) {
    if (!src(req.m[id]).includes(needle)) continue;
    let exports: Record<string, unknown>;
    try {
      exports = req(id) as Record<string, unknown>;
    } catch {
      continue;
    }
    return Object.keys(exports)
      .map((k) => {
        try {
          return exports[k];
        } catch {
          return undefined;
        }
      })
      .filter(isFn);
  }
  return [];
}

// ── Section ───────────────────────────────────────────────

/**
 * Webpack: the memo exported by the module holding the section classes.
 * Vite: class names are separate constants there and the memo is a MobX
 * `observer` wrapper, so it is the memo Steam renders with `label` and
 * `rightColumnSection` (verified live 2026-12-02: one memo, 11 call sites).
 */
export const getAppDetailsSection = once<AnyComponent>(
  "section",
  "our achievements section on the game page",
  () => {
    if (!isVite()) {
      return findExportInModule(
        [
          "AppDetailsSectionContainer",
          "AppDetailsSectionHasLabel",
          "RightColumnSection",
        ],
        isMemo,
      ) as unknown as AnyComponent | null;
    }
    const hit = viteModules.only(
      viteModules.renderedWith(["label", "rightColumnSection"], {
        pick: isMemo,
      }),
    );
    return (hit?.value as AnyComponent | undefined) ?? null;
  },
);

// ── Achievement icon ──────────────────────────────────────

/**
 * Steam's own achievement icon, the one its App-Details carousel draws:
 * props `{achievement: {name, hidden, icon_achieved, icon_unachieved},
 * globalUnlockPercentage, unlocked, pauseAnimation, className, size}`.
 * It sizes the icon square, draws hidden ones as Steam's "?" box, and adds
 * the animated rare glow by Steam's own rule (unlocked, under 10%).
 *
 * Found by its module: the one setting `--icon-size` next to the glow
 * classes. Of its exports, the wrapper that reads `icon_achieved` and not
 * `internal_key` (that one fetches Steam's own percentages by app id).
 */
const isAchievementIcon = (v: unknown): v is AnyComponent =>
  isFn(v) &&
  src(v).includes("icon_achieved") &&
  !src(v).includes("internal_key");

/** Vite: the function whose own source reads `icon_achieved` and
 *  `globalUnlockPercentage` and not `internal_key`. */
export const getAchievementIcon = once<AnyComponent>(
  "achievement-icon",
  "Steam-styled achievement icons (plain images shown)",
  () => {
    if (!isVite()) {
      return findExportInModule(
        ["RareAchievementIconGlowContainerRoot", "--icon-size"],
        isAchievementIcon,
      ) as AnyComponent | null;
    }
    const hit = viteModules.only(
      viteModules.findBySource(
        ["icon_achieved", "globalUnlockPercentage"],
        isAchievementIcon,
      ),
    );
    return (hit?.value as AnyComponent | undefined) ?? null;
  },
);

// ── Features ──────────────────────────────────────────────

export const getFeatureRow = once<AnyComponent>(
  "feature-row",
  "the features list in Game Info",
  () =>
    findExportInModule(
      ["suppresstooltip", "sIconURL"],
      (v): v is AnyComponent =>
        isClassComponent(v) && src(v).includes("sIconURL"),
    ) as AnyComponent | null,
);

/**
 * Vite: the feature list is the component that renders the feature row
 * most often with `suppresstooltip`; its ids are the `feature:` values of
 * those calls, numeric literals or `Enum.Key` references resolved in the
 * same chunk (verified live 2026-12-02: literals, 15 features).
 */
function featureIdsVite(): number[] | null {
  const row = getFeatureRow();
  const rowAt = viteModules.candidates().find((c) => c.value === row);
  if (!rowAt) return null;
  const callers = viteModules.referencing(rowAt.unit, rowAt.name, isFn);
  let best: number[] = [];
  for (const caller of callers) {
    const s = viteModules.candidateSource(caller.value);
    const ids: number[] = [];
    const re = new RegExp(
      `\\(${rowAt.name.replace(
        /\$/g,
        "\\$",
      )},\\{([^{}]*?suppresstooltip[^{}]*?)\\}`,
      "g",
    );
    for (const m of s.matchAll(re)) {
      const ref = /(?:^|,)feature:([\w$.]+)/.exec(m[1])?.[1];
      const id = featureIdValue(rowAt.unit, ref);
      if (id != null && !ids.includes(id)) ids.push(id);
    }
    if (ids.length > best.length) best = ids;
  }
  return best.length ? best : null;
}

function featureIdValue(unit: string, ref: string | undefined): number | null {
  if (!ref) return null;
  if (/^\d+$/.test(ref)) return Number(ref);
  const [alias, key] = ref.split(".");
  if (!alias || !key) return null;
  const enumObj = viteModules.lookupName(unit, alias) as
    | Record<string, unknown>
    | undefined;
  const v = enumObj?.[key];
  return typeof v === "number" ? v : null;
}

/** Steam's own feature list, in its order, as numeric feature ids. */
export const getFeatureIds = once<number[]>(
  "feature-ids",
  "the features list in Game Info",
  () => {
    if (isVite()) return featureIdsVite();
    const req = getWebpackRequire();
    if (!req) return null;
    for (const id of Object.keys(req.m)) {
      const s = src(req.m[id]);
      if (!s.includes(".FeaturesList") || !s.includes("suppresstooltip:!0")) {
        continue;
      }
      const refs = [...s.matchAll(/feature:([\w$]+)\.([\w$]+)/g)];
      if (!refs.length) return null;
      const alias = refs[0][1];
      const modMatch = new RegExp(
        `[,;\\s]${alias.replace(/\$/g, "\\$")}=t\\((\\d+)\\)`,
      ).exec(s);
      if (!modMatch) return null;
      const enumMod = req(modMatch[1]) as Record<string, unknown>;
      const ids = refs
        .filter((r) => r[1] === alias)
        .map((r) => enumMod[r[2]])
        .filter((v): v is number => typeof v === "number");
      return ids.length ? ids : null;
    }
    return null;
  },
);

// ── Compat ────────────────────────────────────────────────

export interface CompatParts {
  deckLabel: (category: number) => string;
  steamOsLabel: (category: number) => string;
  deckIcon: (category: number) => AnyComponent;
  steamOsIcon: (category: number) => AnyComponent;
}

/**
 * Vite: the icon getters are named by the one function that maps each
 * device's readable compat field to its getter,
 * `fl(t.steam_os_compat_category)` / `cl(…t.steam_deck_compat_category)`;
 * the labels hold their `#…_CategoryLabel_Unknown` tokens (verified live
 * 2026-12-02).
 */
function compatPartsVite(): CompatParts | null {
  const getterBefore = (s: string, field: string): string | undefined =>
    new RegExp(`([\\w$]+)\\([^()]*\\.${field}\\)`).exec(s)?.[1];
  let deckIcon: unknown;
  let steamOsIcon: unknown;
  let unit: string | null = null;
  for (const c of viteModules.findBySource(
    ["steam_os_compat_category", "steam_deck_compat_category"],
    isFn,
  )) {
    const s = viteModules.candidateSource(c.value);
    const deckName = getterBefore(s, "steam_deck_compat_category");
    const osName = getterBefore(s, "steam_os_compat_category");
    if (!deckName || !osName || deckName === osName) continue;
    const d = viteModules.lookupName(c.unit, deckName);
    const o = viteModules.lookupName(c.unit, osName);
    if (isFn(d) && isFn(o) && d.length === 1 && o.length === 1) {
      deckIcon = d;
      steamOsIcon = o;
      unit = c.unit;
      break;
    }
  }
  const label = (token: string) =>
    viteModules
      .findBySource([token], isFn)
      .filter((c) => c.unit === unit)
      .map((c) => c.value)
      .sort((a, b) => src(a).length - src(b).length)[0];
  const deckLabel = label("#DeckVerified_CategoryLabel_Unknown");
  const steamOsLabel = label("#SteamOS_CategoryLabel_Unknown");
  if (!isFn(deckIcon) || !isFn(steamOsIcon)) return null;
  if (!isFn(deckLabel) || !isFn(steamOsLabel)) return null;
  return {
    deckLabel: deckLabel as CompatParts["deckLabel"],
    steamOsLabel: steamOsLabel as CompatParts["steamOsLabel"],
    deckIcon: deckIcon as CompatParts["deckIcon"],
    steamOsIcon: steamOsIcon as CompatParts["steamOsIcon"],
  };
}

export const getCompatParts = once<CompatParts>(
  "compat",
  "Steam's own Deck/SteamOS compatibility icons",
  () => {
    if (isVite()) return compatPartsVite();
    const fns = functionsOfModule("#DeckVerified_CategoryLabel_Unknown");
    const deckLabel = fns.find((f) =>
      src(f).includes("#DeckVerified_CategoryLabel_Unknown"),
    );
    const steamOsLabel = fns.find((f) =>
      src(f).includes("#SteamOS_CategoryLabel_Unknown"),
    );
    // Steam's own Deck badge names the Deck icon getter it calls.
    const badge = fns.find((f) => src(f).includes("SteamDeckCompatInfo"));
    const deckIconName = /,\w+=([\w$]+)\(\w+\);return/.exec(src(badge))?.[1];
    const iconGetters = fns.filter(
      (f) =>
        f.length === 1 &&
        /^function [\w$]+\(\w+\)\{return \w+\[\w+\]\|\|/.test(src(f)),
    );
    const deckIcon = iconGetters.find((f) =>
      src(f).startsWith(`function ${deckIconName}(`),
    );
    const steamOsIcon = iconGetters.find((f) => f !== deckIcon);
    if (!deckLabel || !steamOsLabel || !deckIcon || !steamOsIcon) return null;
    return {
      deckLabel: deckLabel as CompatParts["deckLabel"],
      steamOsLabel: steamOsLabel as CompatParts["steamOsLabel"],
      deckIcon: deckIcon as CompatParts["deckIcon"],
      steamOsIcon: steamOsIcon as CompatParts["steamOsIcon"],
    };
  },
);

// ── Collections ───────────────────────────────────────────

export interface CollectionsParts {
  listFor: (appId: number) => Array<{ id: string }>;
  Tile: AnyComponent;
  tileGrid: Record<string, number>;
  Grid: AnyComponent;
  Cell: AnyComponent;
  useScrollContainer: () => { Element?: unknown } | null;
}

/**
 * Vite: every part is read off Steam's own "Found in these collections"
 * renderer (own source holds `GetCollectionListForAppID` and
 * `bNoFooterFilter`), resolved by name in its chunk, then shape-checked
 * (verified live 2026-12-02):
 *   tile  = rendered with `collection` + `bNoFooterFilter` (a memo)
 *   cell  = a rendered function whose own source holds `role:"gridcell"`
 *   grid  = rendered with `scaleGridItems` + `childElements`; its first
 *           spread prop is the tile-size object (`childWidth`, …)
 *   hook  = the call whose result's `.Element` is the grid's
 *           `scrollElement`
 */
function collectionsPartsVite(
  listFor: CollectionsParts["listFor"],
): CollectionsParts | null {
  const anchor = viteModules.only(
    viteModules.findBySource(
      ["GetCollectionListForAppID", "bNoFooterFilter"],
      isFn,
    ),
  );
  if (!anchor) return null;
  const s = viteModules.candidateSource(anchor.value);
  const at = (name: string | undefined) =>
    name ? viteModules.lookupName(anchor.unit, name) : undefined;

  const Tile = at(
    componentsRenderedWith(s, ["collection", "bNoFooterFilter"])[0],
  );
  const Cell = jsxCalls(s)
    .map((c) => at(c.component))
    .find(
      (v) =>
        isFn(v) && hasNeedle(src(v), 'role:"gridcell"') && src(v).length < 400,
    );
  const gridName = componentsRenderedWith(s, [
    "scaleGridItems",
    "childElements",
  ])[0];
  const Grid = at(gridName);
  let tileGrid: unknown;
  if (gridName) {
    const call = s.indexOf(`(${gridName},{`);
    const spread = /\.\.\.([\w$]+)/.exec(s.slice(call, call + 400))?.[1];
    tileGrid = at(spread);
  }
  const scrollVar = /scrollElement:([\w$]+)\.Element/.exec(s)?.[1];
  const hookName = scrollVar
    ? new RegExp(
        `[,;{\\s]${scrollVar.replace(/\$/g, "\\$")}=([\\w$]+)\\(\\)`,
      ).exec(s)?.[1]
    : undefined;
  const useScrollContainer = at(hookName);

  if (!isMemo(Tile) || !isFn(Grid) || !isFn(Cell)) return null;
  if (!isFn(useScrollContainer)) return null;
  if (!src(useScrollContainer).includes("m_mountedSmartScrollContainers")) {
    return null;
  }
  const sizes = tileGrid as Record<string, number> | undefined;
  if (!sizes || typeof sizes.childWidth !== "number") return null;
  return {
    listFor,
    Tile: Tile as unknown as AnyComponent,
    tileGrid: sizes,
    Grid: Grid as AnyComponent,
    Cell: Cell as AnyComponent,
    useScrollContainer:
      useScrollContainer as CollectionsParts["useScrollContainer"],
  };
}

export const getCollectionsParts = once<CollectionsParts>(
  "collections",
  '"Found in these collections" in Game Info',
  () => {
    const store = (
      window as unknown as {
        collectionStore?: {
          GetCollectionListForAppID?: (id: number) => Array<{ id: string }>;
        };
      }
    ).collectionStore;
    if (typeof store?.GetCollectionListForAppID !== "function") return null;
    const listFor = (appId: number) =>
      store.GetCollectionListForAppID!(appId) ?? [];
    if (isVite()) return collectionsPartsVite(listFor);
    const req = getWebpackRequire();
    if (!req) return null;
    let Tile: AnyComponent | null = null;
    let tileGrid: Record<string, number> | null = null;
    let Grid: AnyComponent | null = null;
    let Cell: AnyComponent | null = null;
    let useScrollContainer: CollectionsParts["useScrollContainer"] | null =
      null;
    for (const id of Object.keys(req.m)) {
      const s = src(req.m[id]);
      const wanted =
        s.includes("bNoFooterFilter") ||
        s.includes("refItemsPerRow") ||
        s.includes('role:"gridcell"') ||
        s.includes("m_mountedSmartScrollContainers");
      if (!wanted) continue;
      let exports: Record<string, unknown>;
      try {
        exports = req(id) as Record<string, unknown>;
      } catch {
        continue;
      }
      for (const key of Object.keys(exports)) {
        let v: unknown;
        try {
          v = exports[key];
        } catch {
          continue;
        }
        const vs = isMemo(v) ? src(v.type) : src(v);
        if (!Tile && isMemo(v) && s.includes("bNoFooterFilter")) {
          const sizes = Object.values(exports).find(
            (o) =>
              !!o &&
              typeof o === "object" &&
              "childWidth" in (o as object) &&
              "childHeight" in (o as object),
          ) as Record<string, number> | undefined;
          if (sizes) {
            Tile = v as unknown as AnyComponent;
            tileGrid = sizes;
          }
        }
        if (
          !Grid &&
          isFn(v) &&
          vs.includes("refItemsPerRow") &&
          vs.includes("scaleGridItems")
        ) {
          Grid = v as AnyComponent;
        }
        if (
          !Cell &&
          isFn(v) &&
          vs.includes('role:"gridcell"') &&
          vs.length < 200
        ) {
          Cell = v as AnyComponent;
        }
        if (
          !useScrollContainer &&
          isFn(v) &&
          vs.includes("m_mountedSmartScrollContainers") &&
          vs.length < 300
        ) {
          useScrollContainer = v as CollectionsParts["useScrollContainer"];
        }
      }
    }
    if (!Tile || !tileGrid || !Grid || !Cell || !useScrollContainer)
      return null;
    return {
      listFor,
      Tile,
      tileGrid,
      Grid,
      Cell,
      useScrollContainer,
    };
  },
);

// ── Localization ──────────────────────────────────────────

/**
 * Steam's own string for `token`, with `%1$s`-style slots filled from
 * `args`; `fallback` when Steam has no such token. Used on Steam's own
 * elements so they read exactly as on a Steam game, in Steam's language.
 */
export function steamText(
  token: string,
  fallback: string,
  ...args: Array<string | number>
): string {
  let template: string | undefined;
  try {
    const lm = (
      window as unknown as {
        LocalizationManager?: { LocalizeString?: (t: string) => string };
      }
    ).LocalizationManager;
    template = lm?.LocalizeString?.(token);
  } catch {
    template = undefined;
  }
  if (!template || template === token) return fallback;
  return template.replace(/%(\d+)\$s/g, (_m, n: string) => {
    const v = args[Number(n) - 1];
    return v == null ? "" : String(v);
  });
}

// ── Steam store tags ──────────────────────────────────────

interface StoreItem {
  GetTagIDs?: () => number[];
}
interface StoreItemCache {
  QueueAppRequest: (
    appId: number,
    request: Record<string, unknown>,
  ) => Promise<unknown>;
  GetApp: (appId: number) => StoreItem | undefined;
}

/** Steam's store-item cache (fetches any app's store data on demand). */
export const getStoreItemCache = once<StoreItemCache>(
  "store-item-cache",
  "Steam store tags in Game Info",
  () => {
    const Cache = findExportInModule(
      ["QueueAppRequest", "QueueStoreItemRequest"],
      (v): v is { Get: () => StoreItemCache } =>
        isFn(v) && isFn((v as { Get?: unknown }).Get),
    );
    const cache = Cache?.Get();
    return cache && isFn(cache.QueueAppRequest) && isFn(cache.GetApp)
      ? cache
      : null;
  },
);

/** Tags asked of Steam's store; the caller dedupes and caps. */
const STEAM_TAGS_REQUESTED = 20;

/**
 * The Steam store's own top tags for `steamAppId`, most-voted first, named
 * in the user's Steam language. Empty when Steam's cache or tag names are
 * unavailable.
 */
export async function fetchSteamTopTags(steamAppId: number): Promise<string[]> {
  const cache = getStoreItemCache();
  const store = (
    window as unknown as {
      appStore?: {
        GetLocalizationForStoreTag?: (id: number) => string | undefined;
      };
    }
  ).appStore;
  if (!cache || !store?.GetLocalizationForStoreTag || steamAppId <= 0)
    return [];
  try {
    await cache.QueueAppRequest(steamAppId, {
      include_tag_count: STEAM_TAGS_REQUESTED,
    });
    const ids = cache.GetApp(steamAppId)?.GetTagIDs?.() ?? [];
    const names: string[] = [];
    for (const id of ids) {
      const name = store.GetLocalizationForStoreTag(id);
      if (name) names.push(name);
    }
    return names;
  } catch (e) {
    console.warn("[Unifideck NativeDetails] Steam tags unavailable:", e);
    return [];
  }
}
