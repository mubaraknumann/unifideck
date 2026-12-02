/**
 * Every Steam lookup, against real Steam UI source.
 *
 * `scripts/steam-fixtures/capture.mjs` snapshots, from a running client,
 * each value our resolvers examine (own source, kind, arity, data) plus
 * the values those reference. This rebuilds Decky v4's module scopes from
 * that snapshot and runs the real resolvers and surface installers, so a
 * lookup that would miss, or match two things, on that Steam build fails
 * here. Re-capture on a new Steam UI build (see the script).
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import { beforeAll, describe, expect, it, vi } from "vitest";

vi.mock("@decky/ui", () => ({ MenuItem: () => null, showModal: vi.fn() }));
vi.mock("@decky/api", () => ({ call: vi.fn(async () => ({})), toaster: {} }));
vi.mock("../../../components/modals/ChangeExecutableModal", () => ({
  ChangeExecutableModal: () => null,
}));
vi.mock("../../../components/modals/UninstallFlowModal", () => ({
  UninstallFlowModal: () => null,
}));

interface Entry {
  unit: string;
  name: string;
  kind: string;
  source?: string;
  arity?: number;
  statics?: string[];
  methods?: string[];
  data?: Record<string, unknown>;
  value?: unknown;
}

const MEMO = Symbol.for("react.memo");
const FWD = Symbol.for("react.forward_ref");
const FIXTURE_DIR = join(__dirname, "../../../test-support/steam-fixtures");

const g = globalThis as unknown as Record<string, unknown>;
g.window ??= globalThis;
const w = g.window as Record<string, unknown>;

/** An object answering every method call (a store's singleton). */
function anyMethods(): unknown {
  return new Proxy({}, { get: () => () => undefined });
}

function fakeFn(source: string, arity = 0): (...a: unknown[]) => unknown {
  const f = function () {
    return undefined;
  };
  Object.defineProperty(f, "length", { value: arity });
  f.toString = () => source;
  return f;
}

function fake(e: Entry): unknown {
  const src = e.source ?? "";
  switch (e.kind) {
    case "fn":
    case "class": {
      const f = fakeFn(src, e.arity ?? 0) as unknown as Record<string, unknown>;
      if (e.kind === "class") {
        (f.prototype as Record<string, unknown>).isReactComponent = {};
      }
      for (const s of e.statics ?? []) f[s] = () => anyMethods();
      return f;
    }
    case "memo":
      return { $$typeof: MEMO, type: fakeFn(src) };
    case "fwd":
      return { $$typeof: FWD, render: fakeFn(src) };
    case "instance": {
      const ctor = fakeFn(src);
      const proto: Record<string, unknown> = { constructor: ctor };
      for (const m of e.methods ?? []) proto[m] = () => undefined;
      return Object.create(proto);
    }
    case "data":
      return { ...(e.data ?? {}) };
    default:
      return e.value;
  }
}

function loadFixture(): { clstamp: string; scopes: Map<string, object> } {
  const file = readdirSync(FIXTURE_DIR)
    .filter((f) => /^vite-\d+\.json\.gz$/.test(f))
    .sort()
    .pop();
  if (!file) throw new Error(`no fixture in ${FIXTURE_DIR}`);
  const raw = JSON.parse(gunzipSync(readFileSync(join(FIXTURE_DIR, file))).toString("utf8")) as {
    clstamp: string;
    units: Record<string, Entry[]>;
  };
  // One Steam object can sit in several chunk scopes (imports); live, the
  // index dedupes it by identity. Identical captured values share one fake.
  const shared = new Map<string, unknown>();
  const scopes = new Map<string, object>();
  for (const [unit, entries] of Object.entries(raw.units)) {
    const scope: Record<string, unknown> = {};
    for (const e of entries) {
      const key = e.source && e.kind !== "data" ? `${e.kind}|${e.arity ?? ""}|${e.source}` : null;
      if (key && shared.has(key)) {
        scope[e.name] = shared.get(key);
        continue;
      }
      const value = fake(e);
      if (key) shared.set(key, value);
      scope[e.name] = value;
    }
    scopes.set(unit, scope);
  }
  return { clstamp: raw.clstamp, scopes };
}

let mods: typeof import("./index");
let health: typeof import("./health");
let clstamp = "";

beforeAll(async () => {
  const fx = loadFixture();
  clstamp = fx.clstamp;
  w.CLSTAMP = fx.clstamp;
  w.DFLModules = { moduleScopes: fx.scopes, modules: new Map() };
  w.collectionStore = { GetCollectionListForAppID: () => [] };
  w.appStore = { GetAppOverviewByAppID: () => null };
  mods = await import("./index");
  health = await import("./health");
});

describe(`Steam UI lookups on the captured Vite build`, () => {
  it("is read as a Vite build", () => {
    expect(clstamp).toMatch(/^\d+$/);
    expect(mods.getBackend()).toBe("vite");
  });

  it("finds the action button's forwardRef through its class", async () => {
    const { findActionButton } = await import("../native-app-details/action-button-patch");
    const ref = findActionButton();
    expect(mods.isForwardRef(ref)).toBe(true);
  });

  it("finds App-Details' tabbed page memo", async () => {
    const { findTabbedPage } = await import("../native-app-details/tabs-patch");
    expect(mods.isMemo(findTabbedPage())).toBe(true);
  });

  it("finds every Steam part the native game page reuses", async () => {
    const parts = await import("../native-app-details/steam-parts");
    expect(mods.isMemo(parts.getAppDetailsSection())).toBe(true);
    expect(typeof parts.getAchievementIcon()).toBe("function");
    expect(mods.isClassComponent(parts.getFeatureRow())).toBe(true);
    const ids = parts.getFeatureIds() ?? [];
    expect(ids.length).toBeGreaterThan(5);
    expect(new Set(ids).size).toBe(ids.length);
    const compat = parts.getCompatParts();
    expect(compat).not.toBeNull();
    expect(compat!.deckIcon).not.toBe(compat!.steamOsIcon);
    const collections = parts.getCollectionsParts();
    expect(collections).not.toBeNull();
    expect(collections!.tileGrid.childWidth).toBeGreaterThan(0);
    expect(parts.getStoreItemCache()).not.toBeNull();
    const reports = health.surfaceReports();
    for (const name of [
      "section",
      "achievement-icon",
      "feature-row",
      "feature-ids",
      "compat",
      "collections",
      "store-item-cache",
    ]) {
      expect(reports[`native-part:${name}`]?.state, name).toBe("ok");
    }
  });

  it("finds Steam's AppImage and the library asset store", async () => {
    const { getAppImage } = await import("../native-app-details/app-image");
    expect(mods.isClassComponent(getAppImage())).toBe(true);
    const art = await import("../native-app-details/artwork-patch");
    expect(art.heroPatchNeeded()).toBe(false);
    const undo = art.patchArtwork();
    expect(undo).toBeTypeOf("function");
    undo!();
  });

  it("installs the context-menu and tile-badge patches", async () => {
    const menu = await import("../app-context-menu-patch");
    menu.applyAppContextMenuPatch().unpatch();
    expect(health.surfaceReports()["game-context-menu"]?.state).toBe("ok");
    const tiles = await import("../tile-store-badge-patch");
    const stop = tiles.startTileStoreBadgePatch();
    expect(health.surfaceReports()["tile-store-badges"]?.state).toBe("ok");
    stop();
  });

  it("finds Steam's launch-options dialog", () => {
    const dialog = mods.findExportInModule(
      ["showing launch options"],
      (v): v is unknown => typeof v === "function",
    );
    expect(dialog).toBeTypeOf("function");
  });

  it("resolves every class map our views wear", async () => {
    const named = await import("./named-classes");
    for (const [label, get] of Object.entries(named)) {
      expect(Object.keys(get()).length, label).toBeGreaterThan(0);
    }
    const sets: string[][] = [
      ["StatusAndStats", "GameStatsSection", "PlayBarDetailLabel", "DetailsSection"],
      ["ActionRow", "ActionButtonAndStatusPanel", "AppButtons", "GameInfoQuickLinks"],
      ["GameDescription", "AssociationList", "FeaturesList", "DeckVerifiedInfo"],
      ["AppGameInfoContainer", "GameInfoShadow"],
      ["LinksSection", "Anchor", "Link", "Text"],
      ["AppDetailsSectionContainer", "Highlight", "Body", "BodyGutter"],
      [
        "AchievementCarouselItem",
        "AchivementCarouselItemDetails",
        "HighlightDiv",
        "LockedAchievementsLabel",
      ],
      [
        "AchievementIconWrapper",
        "RareAchievementNoAnimation",
        "RareAchievementIconGlow",
        "IconGlow",
      ],
      ["AppDetailsButton", "BottomRight", "MoreVisible"],
      ["TopCapsule", "ImgSrc", "ImgContainer"],
      ["StreamingSelector", "StreamingCallout", "StreamingCalloutMessageContainer"],
      ["LibraryItemIcons", "SteamDeckCompatIcon"],
      ["TabContentsScroll", "TabRowTabs"],
    ];
    for (const keys of sets) {
      const map = mods.findClassMap(keys);
      expect(
        keys.every((k) => typeof map[k] === "string"),
        keys.join(","),
      ).toBe(true);
    }
    const feature = mods.findClassMap(["Container", "Icon", "ExtraMargin", "Label"], true);
    expect(feature.ExtraMargin).toBeTruthy();
  });

  it("finds Steam's downloads store, the one our downloads are merged into", () => {
    // Same needles as steam-downloads/store-shim.ts. The fixture rebuilds the
    // instance's methods but not its fields, so the shape check there
    // (the three maps) is covered by shims.test.ts.
    const hits = mods.viteModules.findBySource(
      ["RegisterForDownloadItemsUpdate", "m_DownloadItems"],
      (v) =>
        !!v &&
        typeof v === "object" &&
        typeof (v as { RegisterForDownloadItemsUpdate?: unknown })
          .RegisterForDownloadItemsUpdate === "function",
    );
    expect(new Set(hits.map((h) => h.value)).size).toBe(1);
  });

  it("finds Steam's Downloads page class (docs/feasibility/steam-downloads-page.md)", () => {
    const hits = mods.viteModules.findBySource(
      ["RegisterForDownloadItemsUpdate", "mapSectionItems"],
      (v) => mods.isClassComponent(v),
    );
    expect(hits).toHaveLength(1);
  });
});
