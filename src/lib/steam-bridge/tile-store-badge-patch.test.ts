import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({
  memo: { $$typeof: Symbol.for("react.memo"), type: null as unknown },
  steamBadge: null as unknown,
  stores: new Map<number, string>(),
  facet: undefined as unknown,
}));

/** Elements as Steam's JSX makes them: the key apart, children in props. */
vi.mock("react", () => {
  const createElement = (
    type: unknown,
    props: Record<string, unknown> | null,
    ...children: unknown[]
  ) => {
    const { key = null, ...rest } = props ?? {};
    if (children.length) rest.children = children;
    return { type, key, props: rest };
  };
  return { createElement, cloneElement: vi.fn(), Fragment: "fragment" };
});
vi.mock("./kit", async () => ({
  gamepadMainWindow: () => null,
  findInReactTree: (root: unknown, match: (n: unknown) => boolean) => (match(root) ? root : null),
}));
vi.mock("./steam-modules/health", () => ({ reportSurface: () => {} }));
vi.mock("./steam-modules", () => {
  const deckBadge = () => ({ props: { className: "Info " } });
  // The names the resolver looks up in Steam's own source.
  const source =
    "display overview platforms className steam_os_compat_category " +
    "steam_machine_compat_category steam_deck_compat_category" +
    ";return (0,Y.jsx)(Badge,{className:U(Deck,i)})";
  h.steamBadge = () => null;
  return {
    getBackend: () => "vite",
    getWebpackRequire: () => null,
    isFn: () => true,
    isMemo: () => true,
    src: () => "",
    findExportInModule: () => null,
    findClassMap: () => ({
      LibraryItemIcons: "Row",
      SteamDeckCompatIcon: "Icon",
    }),
    viteModules: {
      renderedWith: () => [],
      only: () => ({ value: h.memo }),
      findBySource: () => [{ unit: "u", value: h.steamBadge }],
      candidateSource: () => source,
      lookupName: (_unit: string, name: string) => (name === "Badge" ? deckBadge : "DeckCompat"),
    },
  };
});
vi.mock("../../components/shared/StoreIcon", () => ({ StoreIcon: "icon" }));
vi.mock("../library-filters", () => ({
  getGroupSiblings: () => [],
  getStoreForApp: (id: number) => h.stores.get(id),
}));
vi.mock("../group-duplicates-setting", () => ({
  isGroupDuplicatesEnabled: () => false,
}));
vi.mock("../library-facets", () => ({ getFacet: () => h.facet }));
vi.mock("../device-type", () => ({ activeCompatTrack: () => "steamos" }));

import { startTileStoreBadgePatch, stopTileStoreBadgePatch } from "./tile-store-badge-patch";

const SHORTCUT = 1073741824;
const STEAMOS_COMPATIBLE = 2 << 4;

interface El {
  type: unknown;
  key: string | null;
  props: Record<string, unknown>;
}

/** The icon row's children after our patch, for a tile Steam drew `kids` in. */
function render(app: Record<string, unknown>, kids: unknown[] = []): El[] {
  const row = { type: "div", key: null, props: { className: "Row", children: kids } };
  stopTileStoreBadgePatch();
  h.memo.type = () => row;
  startTileStoreBadgePatch();
  (h.memo.type as (p: unknown) => unknown)({ app });
  return row.props.children as El[];
}

const epicGame = (over: Record<string, unknown> = {}) => ({
  appid: 3000000001,
  app_type: SHORTCUT,
  steam_hw_compat_category_packed: STEAMOS_COMPATIBLE,
  BIsModOrShortcut: () => true,
  ...over,
});

beforeEach(() => h.stores.set(3000000001, "epic"));
afterEach(() => {
  stopTileStoreBadgePatch();
  h.stores.clear();
  h.facet = undefined;
});

describe("library tile badges", () => {
  it("adds the logos and Steam's own badge to a store game", () => {
    const [logos, official] = render(epicGame());
    expect(logos.props.stores).toEqual(["epic"]);
    expect(official.type).toBe(h.steamBadge);
    expect(official.props).toMatchObject({
      display: 2,
      className: "Icon unifideck-official-badge",
    });
  });

  // Decky Metadata answers false while the game's page is open and just after.
  it("keeps the logos when the game passes for a Steam one", () => {
    const steams = { type: h.steamBadge, key: null, props: { overview: {}, className: "Icon" } };
    const kids = render(epicGame({ BIsModOrShortcut: () => false }), [steams]);
    expect(kids).toHaveLength(2);
    expect(kids[0]).toBe(steams);
    expect(kids[1].props.stores).toEqual(["epic"]);
  });

  it("shows Steam's badge, as unknown, when nothing rates the game", () => {
    const app = epicGame({ steam_hw_compat_category_packed: 3 });
    const [, official] = render(app);
    expect(official.type).toBe(h.steamBadge);
    expect(official.props.overview).toBe(app);
  });

  it("gives Steam's badge our rating when Steam's own is empty", () => {
    h.facet = { compat_categories: { steamos: 2 } };
    const app = epicGame({ steam_hw_compat_category_packed: 0 });
    const [, official] = render(app);
    const overview = official.props.overview as Record<string, unknown>;
    expect(overview.steam_os_compat_category).toBe(2);
    expect(overview.appid).toBe(3000000001);
    expect("steam_os_compat_category" in app).toBe(false);
    // The same view again, so the badge does not re-render for nothing.
    expect(render(app)[1].props.overview).toBe(overview);
  });

  it("does not touch a Steam game or the user's own shortcut", () => {
    expect(
      render({ ...epicGame(), appid: 570, app_type: 1, BIsModOrShortcut: () => false }),
    ).toEqual([]);
    expect(render(epicGame({ appid: 3000000002 }))).toEqual([]);
  });
});
