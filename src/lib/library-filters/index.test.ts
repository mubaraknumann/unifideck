// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";

vi.mock("@decky/api", () => ({ call: vi.fn() }));
vi.mock("../../api/useRPC", () => ({
  unwrapRpcEnvelope: (raw: unknown) => raw,
}));
vi.mock("../protondb-cache", () => ({
  meetsGreatOnCurrentDevice: vi.fn(),
  getCachedCompatByTitle: vi.fn(),
  getCachedRating: vi.fn(),
  loadCompatCacheFromBackend: vi.fn(),
}));
vi.mock("../library-facets", () => ({
  getCompatByShortcutAppId: vi.fn(),
  loadFacets: vi.fn(),
}));
vi.mock("../device-type", () => ({
  activeCompatTrack: () => "deck",
}));
vi.mock("../../api/event-bus-client", () => ({
  EventBusClient: {
    subscribe: vi.fn(),
  },
}));
// The real module is localStorage-backed, and this test environment's
// `window.localStorage` doesn't implement `setItem`/`getItem` (a known
// jsdom/vitest-environment limitation — see the pre-existing, unrelated
// `collection-manager.test.ts` failures for the same root cause). An
// in-memory stand-in keeps these tests deterministic without depending
// on that.
vi.mock("../group-duplicates-setting", () => {
  let enabled = false;
  return {
    GROUP_DUPLICATES_EVENT: "unifideck:group-duplicates-change",
    isGroupDuplicatesEnabled: () => enabled,
    setGroupDuplicatesEnabled: (on: boolean) => {
      enabled = on;
    },
  };
});

import { call } from "@decky/api";
import { meetsGreatOnCurrentDevice } from "../protondb-cache";
import {
  runFilter,
  unifideckGameCache,
  validThirdPartyCache,
  loadUnifideckCache,
  isUnifideckCacheLoaded,
  updateUnifideckCache,
  updateSingleGameStatus,
  isHiddenDuplicate,
  getGroupSiblings,
  appIdsMatch,
  isHiddenSteamVersion,
  getMicrosoftAccess,
  type UnifideckGameInput,
} from "./index";
import { isGroupDuplicatesEnabled, setGroupDuplicatesEnabled } from "../group-duplicates-setting";
import { getGameStateVersion } from "../game-state-version";
import type { SteamAppOverview } from "../../types/steam";

const NON_STEAM_APP_TYPE = 1073741824;
const mockCall = vi.mocked(call);

// Every test in this file should start from the documented default (off).
afterEach(() => {
  setGroupDuplicatesEnabled(false);
});

describe("library-filters/index.ts installed filter", () => {
  beforeEach(() => {
    unifideckGameCache.clear();
    validThirdPartyCache.clear();
  });

  it("includes an installed Steam game", () => {
    const app = {
      appid: 12345,
      app_type: 1, // Native Steam Game
      installed: true,
      display_name: "Steam Game",
    } as unknown as SteamAppOverview;

    const result = runFilter({ type: "installed", params: { installed: true } }, app);
    expect(result).toBe(true);
  });

  it("excludes an uninstalled Steam game", () => {
    const app = {
      appid: 12345,
      app_type: 1,
      installed: false,
      display_name: "Steam Game",
    } as unknown as SteamAppOverview;

    const result = runFilter({ type: "installed", params: { installed: true } }, app);
    expect(result).toBe(false);
  });

  it("includes an installed Unified game", () => {
    unifideckGameCache.set(999, {
      store: "epic",
      isInstalled: true,
    });

    const app = {
      appid: 999,
      app_type: NON_STEAM_APP_TYPE,
      installed: true,
      display_name: "Unified Game",
    } as unknown as SteamAppOverview;

    const result = runFilter({ type: "installed", params: { installed: true } }, app);
    expect(result).toBe(true);
  });

  it("excludes an uninstalled Unified game", () => {
    unifideckGameCache.set(999, {
      store: "epic",
      isInstalled: false,
    });

    const app = {
      appid: 999,
      app_type: NON_STEAM_APP_TYPE,
      installed: true, // Steam might report it as installed because it's a shortcut
      display_name: "Unified Game",
    } as unknown as SteamAppOverview;

    const result = runFilter({ type: "installed", params: { installed: true } }, app);
    expect(result).toBe(false);
  });

  it("excludes non-Unifideck third-party shortcuts", () => {
    const app = {
      appid: 777,
      app_type: NON_STEAM_APP_TYPE,
      installed: true,
      display_name: "Custom Shortcut",
    } as unknown as SteamAppOverview;

    const result = runFilter({ type: "installed", params: { installed: true } }, app);
    expect(result).toBe(false);
  });
});

describe('"all" filter hides non-primary cross-store duplicates', () => {
  beforeEach(() => {
    unifideckGameCache.clear();
    validThirdPartyCache.clear();
    setGroupDuplicatesEnabled(true); // this describe block tests the hidden case
  });

  function appFor(appId: number): SteamAppOverview {
    return {
      appid: appId,
      app_type: NON_STEAM_APP_TYPE,
      installed: false,
      display_name: "whatever",
    } as unknown as SteamAppOverview;
  }

  it("shows only the primary tile for a duplicate group, hides the rest", () => {
    const games: UnifideckGameInput[] = [
      {
        appId: 1,
        store: "epic",
        isInstalled: false,
        title: "Doors - Paradox",
        dedupeGroupId: "doors paradox",
      },
      {
        appId: 2,
        store: "amazon",
        isInstalled: false,
        title: "Doors: Paradox",
        dedupeGroupId: "doors paradox",
      },
    ];
    updateUnifideckCache(games);

    const visible = games.filter((g) => runFilter({ type: "all", params: {} }, appFor(g.appId)));
    expect(visible).toHaveLength(1);
    // Fixed store priority (no installed copy): epic beats amazon.
    expect(visible[0].appId).toBe(1);
    expect(isHiddenDuplicate(2)).toBe(true);
    expect(isHiddenDuplicate(1)).toBe(false);
  });

  it("prefers an installed copy as the surviving tile over store priority", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false, dedupeGroupId: "g" },
      { appId: 2, store: "amazon", isInstalled: true, dedupeGroupId: "g" },
    ];
    updateUnifideckCache(games);

    expect(isHiddenDuplicate(2)).toBe(false);
    expect(isHiddenDuplicate(1)).toBe(true);
  });

  it("leaves ungrouped games untouched", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false },
      { appId: 2, store: "gog", isInstalled: false },
    ];
    updateUnifideckCache(games);

    const visible = games.filter((g) => runFilter({ type: "all", params: {} }, appFor(g.appId)));
    expect(visible).toHaveLength(2);
  });

  // B.9 — same-store Xbox console variants must not pick the older
  // "Xbox One"-only tag over an unsuffixed/Series X|S sibling.
  it("prefers an unsuffixed/Series X|S title over an Xbox One tag from the same store", () => {
    const games: UnifideckGameInput[] = [
      {
        appId: 1,
        store: "microsoft",
        isInstalled: false,
        title: "NHL 24 Xbox One",
        dedupeGroupId: "nhl 24",
      },
      {
        appId: 2,
        store: "microsoft",
        isInstalled: false,
        title: "NHL 24 Xbox Series X|S",
        dedupeGroupId: "nhl 24",
      },
    ];
    updateUnifideckCache(games);

    expect(isHiddenDuplicate(1)).toBe(true);
    expect(isHiddenDuplicate(2)).toBe(false);
  });

  it("still exposes every sibling via getGroupSiblings for the detail-page switcher", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false, dedupeGroupId: "g" },
      { appId: 2, store: "amazon", isInstalled: true, dedupeGroupId: "g" },
    ];
    updateUnifideckCache(games);

    expect(
      getGroupSiblings(1)
        .map((s) => s.appId)
        .sort(),
    ).toEqual([1, 2]);
    expect(
      getGroupSiblings(2)
        .map((s) => s.appId)
        .sort(),
    ).toEqual([1, 2]);
  });
});

// B.7 — the Installed tab must still show an installed copy even when
// "Group duplicates" hides it from All Games in favour of a real Steam
// copy that ISN'T confirmed installed. `steamOwnedAppId` only means "the
// user owns this on Steam" (it can come from the frontend's full-library
// push, which also covers owned-but-not-installed titles) — not "the
// Steam copy is installed" — so a Unifideck copy the user actually
// installed (the review's example: GOG Bastion) must not disappear from
// Installed just because Steam's own (uninstalled) copy is the All-Games
// representative.
describe("installed tab shows an installed Steam-owned-redundant copy (B.7)", () => {
  beforeEach(() => {
    unifideckGameCache.clear();
    validThirdPartyCache.clear();
    setGroupDuplicatesEnabled(true);
  });

  function installedApp(appId: number): SteamAppOverview {
    return {
      appid: appId,
      app_type: NON_STEAM_APP_TYPE,
      installed: true,
      display_name: "whatever",
    } as unknown as SteamAppOverview;
  }

  it("keeps an installed, Steam-owned-redundant singleton visible on Installed", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "gog", isInstalled: true, steamOwnedAppId: 420110 },
    ];
    updateUnifideckCache(games);

    // Hidden from "All Games" — Steam's own tile is the representative.
    expect(runFilter({ type: "all", params: {} }, installedApp(1))).toBe(false);
    // Still shows on Installed: this copy genuinely is installed, and
    // steamOwnedAppId alone says nothing about whether Steam's copy is.
    expect(runFilter({ type: "installed", params: { installed: true } }, installedApp(1))).toBe(
      true,
    );
  });

  it("keeps the exception per cross-store group too, not just singletons", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "gog", isInstalled: true, dedupeGroupId: "g", steamOwnedAppId: 420110 },
      { appId: 2, store: "epic", isInstalled: false, dedupeGroupId: "g" },
    ];
    updateUnifideckCache(games);

    expect(runFilter({ type: "all", params: {} }, installedApp(1))).toBe(false);
    expect(runFilter({ type: "installed", params: { installed: true } }, installedApp(1))).toBe(
      true,
    );
    // The other (uninstalled) sibling stays hidden from Installed too —
    // it isn't installed, so there's nothing to exempt it for.
    expect(runFilter({ type: "installed", params: { installed: true } }, installedApp(2))).toBe(
      false,
    );
  });

  it("still hides a plain non-primary duplicate (no steamOwnedAppId) from Installed", () => {
    // Two Unifideck copies, one installed, one not — the installed one
    // wins the primary pick outright (pickGroupPrimary prefers installed
    // first), so there's no "installed but hidden" case to exempt here;
    // this just pins that the ordinary path is untouched.
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false, dedupeGroupId: "g" },
      { appId: 2, store: "amazon", isInstalled: true, dedupeGroupId: "g" },
    ];
    updateUnifideckCache(games);

    expect(runFilter({ type: "installed", params: { installed: true } }, installedApp(2))).toBe(
      true,
    );
    expect(runFilter({ type: "installed", params: { installed: true } }, installedApp(1))).toBe(
      false,
    );
  });
});

// B.8 — SHORTCUT_INSTALL_STATE_CHANGED (routed through
// `updateSingleGameStatus`) must recompute which group member is
// "primary" instead of leaving the bulk-load snapshot stale. Before this
// fix, installing a non-primary copy left it hidden until the next full
// cache reload.
describe("updateSingleGameStatus recomputes the group primary (B.8)", () => {
  beforeEach(() => {
    unifideckGameCache.clear();
    validThirdPartyCache.clear();
    setGroupDuplicatesEnabled(true);
  });

  function appFor(appId: number): SteamAppOverview {
    return {
      appid: appId,
      app_type: NON_STEAM_APP_TYPE,
      installed: false,
      display_name: "whatever",
    } as unknown as SteamAppOverview;
  }

  it("re-picks the primary once the previously-non-primary copy installs", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false, dedupeGroupId: "g" },
      { appId: 2, store: "amazon", isInstalled: false, dedupeGroupId: "g" },
    ];
    updateUnifideckCache(games);
    // Neither installed: STORE_PRIORITY picks epic (appId 1) as primary.
    expect(isHiddenDuplicate(1)).toBe(false);
    expect(isHiddenDuplicate(2)).toBe(true);

    // The user installs the amazon copy — SHORTCUT_INSTALL_STATE_CHANGED
    // fires for appId 2 with isInstalled: true.
    updateSingleGameStatus({ appId: 2, store: "amazon", isInstalled: true });

    // amazon must now be the primary (installed beats store priority),
    // and epic — no longer installed nor first-priority-among-installed —
    // becomes the hidden one.
    expect(isHiddenDuplicate(2)).toBe(false);
    expect(isHiddenDuplicate(1)).toBe(true);
    expect(runFilter({ type: "all", params: {} }, appFor(2))).toBe(true);
    expect(runFilter({ type: "all", params: {} }, appFor(1))).toBe(false);
  });

  it("reverts the primary when that copy is uninstalled again", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false, dedupeGroupId: "g" },
      { appId: 2, store: "amazon", isInstalled: true, dedupeGroupId: "g" },
    ];
    updateUnifideckCache(games);
    expect(isHiddenDuplicate(2)).toBe(false); // amazon installed, wins primary

    updateSingleGameStatus({ appId: 2, store: "amazon", isInstalled: false });

    // Nothing installed any more — falls back to STORE_PRIORITY (epic).
    expect(isHiddenDuplicate(1)).toBe(false);
    expect(isHiddenDuplicate(2)).toBe(true);
  });
});

describe("Steam-owned cross-reference", () => {
  beforeEach(() => {
    unifideckGameCache.clear();
    validThirdPartyCache.clear();
    setGroupDuplicatesEnabled(true); // this describe block tests the hidden case
  });

  function appFor(appId: number): SteamAppOverview {
    return {
      appid: appId,
      app_type: NON_STEAM_APP_TYPE,
      installed: false,
      display_name: "whatever",
    } as unknown as SteamAppOverview;
  }

  it("hides a singleton Unifideck game already owned on real Steam", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false, steamOwnedAppId: 632470 },
    ];
    updateUnifideckCache(games);

    expect(isHiddenDuplicate(1)).toBe(true);
    expect(runFilter({ type: "all", params: {} }, appFor(1))).toBe(false);
  });

  it("hides every cross-store copy when any of them is also Steam-owned", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false, dedupeGroupId: "g" },
      {
        appId: 2,
        store: "amazon",
        isInstalled: true,
        dedupeGroupId: "g",
        steamOwnedAppId: 632470,
      },
    ];
    updateUnifideckCache(games);

    expect(isHiddenDuplicate(1)).toBe(true);
    expect(isHiddenDuplicate(2)).toBe(true);
  });

  it("leaves a non-Steam-owned game visible", () => {
    const games: UnifideckGameInput[] = [{ appId: 1, store: "epic", isInstalled: false }];
    updateUnifideckCache(games);

    expect(isHiddenDuplicate(1)).toBe(false);
    expect(runFilter({ type: "all", params: {} }, appFor(1))).toBe(true);
  });

  it("adds a synthetic steam sibling for an otherwise-ungrouped title", () => {
    const games: UnifideckGameInput[] = [
      {
        appId: 1,
        store: "epic",
        isInstalled: false,
        title: "Disco Elysium",
        steamOwnedAppId: 632470,
      },
    ];
    updateUnifideckCache(games);

    const siblings = getGroupSiblings(1);
    expect(siblings).toHaveLength(2);
    expect(siblings.map((s) => s.store).sort()).toEqual(["epic", "steam"]);
    expect(siblings.find((s) => s.store === "steam")?.appId).toBe(632470);
  });

  it("carries the Steam copy's own edition label onto the synthetic sibling", () => {
    const games: UnifideckGameInput[] = [
      {
        appId: 1,
        store: "epic",
        isInstalled: false,
        title: "Disco Elysium",
        steamOwnedAppId: 632470,
        steamOwnedEditionLabel: "The Final Cut",
      },
    ];
    updateUnifideckCache(games);

    const steamSibling = getGroupSiblings(1).find((s) => s.store === "steam");
    expect(steamSibling?.editionLabel).toBe("The Final Cut");
  });

  it("appends the steam sibling onto an existing cross-store group", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false, dedupeGroupId: "g" },
      {
        appId: 2,
        store: "amazon",
        isInstalled: false,
        dedupeGroupId: "g",
        steamOwnedAppId: 632470,
        steamOwnedEditionLabel: "The Final Cut",
      },
    ];
    updateUnifideckCache(games);

    const siblings = getGroupSiblings(1);
    expect(siblings.map((s) => s.store).sort()).toEqual(["amazon", "epic", "steam"]);
    // The label came from the entry that actually carried steamOwnedAppId
    // (appId 2), even though we queried from a different member (appId 1).
    expect(siblings.find((s) => s.store === "steam")?.editionLabel).toBe("The Final Cut");
  });

  it("resolves siblings when queried by the real Steam appid (native Steam page)", () => {
    const games: UnifideckGameInput[] = [
      {
        appId: 1,
        store: "epic",
        isInstalled: false,
        title: "Disco Elysium",
        steamOwnedAppId: 632470,
      },
    ];
    updateUnifideckCache(games);

    // The native Disco Elysium app-details page is opened by its own real
    // Steam appid (632470), which is never a key in unifideckGameCache —
    // only Unifideck shortcut appIds are. getGroupSiblings must still find
    // the Epic copy via the reverse index.
    const siblings = getGroupSiblings(632470);
    expect(siblings.map((s) => s.store).sort()).toEqual(["epic", "steam"]);
  });

  it("resolves siblings by real Steam appid for a multi-store group too", () => {
    const games: UnifideckGameInput[] = [
      { appId: 1, store: "epic", isInstalled: false, dedupeGroupId: "g" },
      {
        appId: 2,
        store: "amazon",
        isInstalled: false,
        dedupeGroupId: "g",
        steamOwnedAppId: 632470,
      },
    ];
    updateUnifideckCache(games);

    const siblings = getGroupSiblings(632470);
    expect(siblings.map((s) => s.store).sort()).toEqual(["amazon", "epic", "steam"]);
  });

  it("returns [] for an unrelated real Steam appid with no Unifideck match", () => {
    expect(getGroupSiblings(999999)).toEqual([]);
  });
});

describe("appIdsMatch", () => {
  it("matches identical values", () => {
    expect(appIdsMatch(12345, 12345)).toBe(true);
  });

  it("matches an unsigned shortcut appid against its signed (negative) variant", () => {
    const unsigned = 3894638122; // > 0x7fffffff
    const signed = unsigned - 0x100000000; // negative int32 form
    expect(appIdsMatch(unsigned, signed)).toBe(true);
    expect(appIdsMatch(signed, unsigned)).toBe(true);
  });

  it("does not match unrelated appids", () => {
    expect(appIdsMatch(1, 2)).toBe(false);
  });
});

describe('"Group duplicates" setting', () => {
  beforeEach(() => {
    unifideckGameCache.clear();
    validThirdPartyCache.clear();
  });

  afterEach(() => {
    vi.mocked(meetsGreatOnCurrentDevice).mockReset();
  });

  function appFor(appId: number): SteamAppOverview {
    return {
      appid: appId,
      app_type: NON_STEAM_APP_TYPE,
      installed: true,
      display_name: "whatever",
    } as unknown as SteamAppOverview;
  }

  const duplicateGames: UnifideckGameInput[] = [
    { appId: 1, store: "epic", isInstalled: true, dedupeGroupId: "g" },
    { appId: 2, store: "amazon", isInstalled: true, dedupeGroupId: "g" },
  ];

  it("defaults to off — isGroupDuplicatesEnabled() is false with no prior choice", () => {
    expect(isGroupDuplicatesEnabled()).toBe(false);
  });

  it("off by default: the All Games tab shows every store's copy separately", () => {
    updateUnifideckCache(duplicateGames);

    const visible = duplicateGames.filter((g) =>
      runFilter({ type: "all", params: {} }, appFor(g.appId)),
    );
    expect(visible).toHaveLength(2);
  });

  it("on: the All Games tab collapses to the primary tile only", () => {
    setGroupDuplicatesEnabled(true);
    updateUnifideckCache(duplicateGames);

    const visible = duplicateGames.filter((g) =>
      runFilter({ type: "all", params: {} }, appFor(g.appId)),
    );
    expect(visible).toHaveLength(1);
  });

  it("off by default: the Installed tab shows every store's copy separately", () => {
    updateUnifideckCache(duplicateGames);

    const visible = duplicateGames.filter((g) =>
      runFilter({ type: "installed", params: { installed: true } }, appFor(g.appId)),
    );
    expect(visible).toHaveLength(2);
  });

  it("on: the Installed tab also collapses duplicates to the primary tile", () => {
    setGroupDuplicatesEnabled(true);
    updateUnifideckCache(duplicateGames);

    const visible = duplicateGames.filter((g) =>
      runFilter({ type: "installed", params: { installed: true } }, appFor(g.appId)),
    );
    expect(visible).toHaveLength(1);
  });

  it("off by default: the Great on Deck tab shows every store's copy separately", () => {
    vi.mocked(meetsGreatOnCurrentDevice).mockReturnValue(true);
    updateUnifideckCache(duplicateGames);

    const visible = duplicateGames.filter((g) =>
      runFilter({ type: "deckCompat", params: {} }, appFor(g.appId)),
    );
    expect(visible).toHaveLength(2);
  });

  it("on: the Great on Deck tab also collapses duplicates to the primary tile", () => {
    vi.mocked(meetsGreatOnCurrentDevice).mockReturnValue(true);
    setGroupDuplicatesEnabled(true);
    updateUnifideckCache(duplicateGames);

    const visible = duplicateGames.filter((g) =>
      runFilter({ type: "deckCompat", params: {} }, appFor(g.appId)),
    );
    expect(visible).toHaveLength(1);
  });

  it("isHiddenDuplicate itself is unaffected by the setting — only the tab filters gate on it", () => {
    updateUnifideckCache(duplicateGames);
    // Group membership is computed unconditionally; "off" only stops the
    // tab filters from acting on it.
    expect(isHiddenDuplicate(1) || isHiddenDuplicate(2)).toBe(true);
  });
});

describe("loadUnifideckCache fail-open (UD-043 / UD-008)", () => {
  beforeEach(async () => {
    // Reset the module-level retry counter via a successful load so
    // each test starts from a clean retry budget regardless of order.
    mockCall.mockReset();
    mockCall.mockResolvedValueOnce([]);
    await loadUnifideckCache();
    unifideckGameCache.clear();
    mockCall.mockReset();
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.clearAllTimers();
    vi.useRealTimers();
  });

  const okRow = (appId: number) => ({
    app_id: appId,
    store: "epic",
    installed: true,
    store_game_id: String(appId),
  });

  it("populates the cache on a successful RPC", async () => {
    mockCall.mockResolvedValueOnce([okRow(999)]);
    await loadUnifideckCache();
    expect(unifideckGameCache.has(999)).toBe(true);
    expect(isUnifideckCacheLoaded()).toBe(true);
  });

  it("does NOT wipe an existing cache when the RPC fails", async () => {
    // Seed a good cache first.
    mockCall.mockResolvedValueOnce([okRow(999)]);
    await loadUnifideckCache();
    expect(unifideckGameCache.has(999)).toBe(true);

    // A later transient failure must not clear the previously-loaded
    // games — that was the UD-043 "synced but 0 shown" bug.
    mockCall.mockRejectedValueOnce(new Error("network down"));
    await loadUnifideckCache();
    expect(unifideckGameCache.has(999)).toBe(true);
  });

  it("retries with backoff after a failure, then succeeds", async () => {
    // First call rejects, the scheduled retry resolves.
    mockCall.mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce([okRow(1234)]);

    await loadUnifideckCache();
    expect(unifideckGameCache.has(1234)).toBe(false); // not yet

    // Advance past the backoff window (generous — the base delay
    // scales with the module-level retry count, which other tests in
    // this file may have bumped). The scheduled retry fires + resolves.
    await vi.advanceTimersByTimeAsync(10_000);
    expect(unifideckGameCache.has(1234)).toBe(true);
  });
});

// C.12 — a re-sync must invalidate an already-mounted detail page's
// store switcher. `injectStoreSwitcher` keys its element on
// `getGameStateVersion` (from `lib/game-state-version`, NOT this
// module's own internal `gameStateVersion` map), so `loadUnifideckCache`
// bumping that shared counter is what lets a stale switcher be replaced
// once Steam's route does re-render.
describe("loadUnifideckCache bumps detail-page version on a group change (C.12)", () => {
  const groupRow = (appId: number, dedupeGroupId: string | null) => ({
    app_id: appId,
    store: "epic",
    installed: true,
    store_game_id: String(appId),
    dedupe_group_id: dedupeGroupId,
  });

  beforeEach(async () => {
    mockCall.mockReset();
    mockCall.mockResolvedValueOnce([]);
    await loadUnifideckCache();
    unifideckGameCache.clear();
    mockCall.mockReset();
  });

  it("bumps the version when an appId's dedupe group changes", async () => {
    mockCall.mockResolvedValueOnce([groupRow(555, null)]);
    await loadUnifideckCache();
    const before = getGameStateVersion(555);

    // Same appId, now grouped — the switcher would go from "hidden
    // (fewer than 2 siblings)" to "shown"; a mounted detail page must
    // pick that up.
    mockCall.mockResolvedValueOnce([groupRow(555, "some-group")]);
    await loadUnifideckCache();

    expect(getGameStateVersion(555)).toBeGreaterThan(before);
  });

  it("does not bump the version on an identical reload (no-op sync)", async () => {
    mockCall.mockResolvedValueOnce([groupRow(555, "some-group")]);
    await loadUnifideckCache();
    const before = getGameStateVersion(555);

    mockCall.mockResolvedValueOnce([groupRow(555, "some-group")]);
    await loadUnifideckCache();

    expect(getGameStateVersion(555)).toBe(before);
  });
});

// Owning several Steam versions of one game (BioShock + Remastered, on
// Steam AND on GOG): the switcher lists every copy, and the library shows
// one Steam tile for the pair.
describe("several owned Steam versions of one game", () => {
  const versions = [
    { appId: 7670, editionLabel: undefined },
    { appId: 409710, editionLabel: "Remastered" },
  ];
  const games: UnifideckGameInput[] = [
    {
      appId: 1,
      store: "gog",
      isInstalled: false,
      title: "BioShock",
      dedupeGroupId: "bioshock",
      steamOwnedAppId: 7670,
      steamVersions: versions,
    },
    {
      appId: 2,
      store: "gog",
      isInstalled: false,
      title: "BioShock Remastered",
      dedupeGroupId: "bioshock",
      editionLabel: "Remastered",
      steamOwnedAppId: 409710,
      steamOwnedEditionLabel: "Remastered",
      steamVersions: versions,
    },
  ];

  function steamApp(appId: number): SteamAppOverview {
    return { appid: appId, app_type: 1, display_name: "BioShock" } as unknown as SteamAppOverview;
  }

  beforeEach(() => {
    unifideckGameCache.clear();
    setGroupDuplicatesEnabled(true);
    updateUnifideckCache(games);
  });

  it("lists both Steam versions and both GOG copies from any of the four pages", () => {
    for (const page of [1, 2, 7670, 409710]) {
      const listed = getGroupSiblings(page).map((s) => `${s.store}:${s.appId}`);
      expect(listed.sort()).toEqual(["gog:1", "gog:2", "steam:409710", "steam:7670"]);
    }
  });

  it("keeps each Steam version's own edition label", () => {
    const steam = getGroupSiblings(1).filter((s) => s.store === "steam");
    expect(steam.find((s) => s.appId === 409710)?.editionLabel).toBe("Remastered");
    expect(steam.find((s) => s.appId === 7670)?.editionLabel).toBeUndefined();
  });

  it("shows one Steam tile for the pair while grouping is on", () => {
    const all = { type: "all" as const, params: {} };
    // Neither installed: the newest (the remaster) represents the game.
    expect(runFilter(all, steamApp(409710))).toBe(true);
    expect(runFilter(all, steamApp(7670))).toBe(false);
    expect(isHiddenSteamVersion(7670)).toBe(true);

    setGroupDuplicatesEnabled(false);
    expect(runFilter(all, steamApp(7670))).toBe(true);
  });

  it("prefers the installed Steam version", () => {
    (window as unknown as { appStore?: unknown }).appStore = {
      GetAppOverviewByAppID: (id: number) => ({ installed: id === 7670 }),
    };
    try {
      expect(isHiddenSteamVersion(7670)).toBe(false);
      expect(isHiddenSteamVersion(409710)).toBe(true);
    } finally {
      delete (window as unknown as { appStore?: unknown }).appStore;
    }
  });
});

describe("store-supplied variant metadata reaches group siblings", () => {
  const variantRow = (
    appId: number,
    metadata: Record<string, unknown> | undefined,
    group: string | null = "variants",
  ) => ({
    app_id: appId,
    store: "gamevault",
    installed: false,
    store_game_id: String(appId),
    dedupe_group_id: group,
    metadata,
  });

  beforeEach(async () => {
    mockCall.mockReset();
    mockCall.mockResolvedValueOnce([]);
    await loadUnifideckCache();
    unifideckGameCache.clear();
    mockCall.mockReset();
  });

  it("carries disambiguators and default_rank from each row's metadata", async () => {
    mockCall.mockResolvedValueOnce([
      variantRow(601, { disambiguators: ["Linux", "Ghostship"], default_rank: 0 }),
      variantRow(602, { disambiguators: ["Linux", "sm64coopdx"], default_rank: 1 }),
    ]);
    await loadUnifideckCache();
    const siblings = getGroupSiblings(601);
    expect(siblings.find((s) => s.appId === 601)).toMatchObject({
      disambiguators: ["Linux", "Ghostship"],
      defaultRank: 0,
    });
    expect(siblings.find((s) => s.appId === 602)).toMatchObject({
      disambiguators: ["Linux", "sm64coopdx"],
      defaultRank: 1,
    });
  });

  it("leaves both fields undefined for rows without the metadata keys", async () => {
    mockCall.mockResolvedValueOnce([variantRow(601, undefined), variantRow(602, {})]);
    await loadUnifideckCache();
    expect(getGroupSiblings(601)).toHaveLength(2);
    for (const s of getGroupSiblings(601)) {
      expect(s.disambiguators).toBeUndefined();
      expect(s.defaultRank).toBeUndefined();
    }
  });

  it("treats malformed metadata as absent", async () => {
    mockCall.mockResolvedValueOnce([
      variantRow(601, { disambiguators: "Linux", default_rank: "0" }),
      variantRow(602, { disambiguators: [1, null], default_rank: Number.NaN }),
    ]);
    await loadUnifideckCache();
    expect(getGroupSiblings(601)).toHaveLength(2);
    for (const s of getGroupSiblings(601)) {
      expect(s.disambiguators).toBeUndefined();
      expect(s.defaultRank).toBeUndefined();
    }
  });

  it("bumps the detail-page version when disambiguators change, not on an identical reload", async () => {
    const rows = (entry: string) => [
      variantRow(601, { disambiguators: [entry] }),
      variantRow(602, { disambiguators: ["other"] }),
    ];
    mockCall.mockResolvedValueOnce(rows("Linux"));
    await loadUnifideckCache();
    const before = getGameStateVersion(601);

    mockCall.mockResolvedValueOnce(rows("Linux"));
    await loadUnifideckCache();
    expect(getGameStateVersion(601)).toBe(before);

    mockCall.mockResolvedValueOnce(rows("Windows"));
    await loadUnifideckCache();
    expect(getGameStateVersion(601)).toBeGreaterThan(before);
  });

  it("bumps every sibling's version when only one member's variant data changes", async () => {
    const rows = (entry: string) => [
      variantRow(601, { disambiguators: ["Linux"] }),
      variantRow(602, { disambiguators: [entry] }),
    ];
    mockCall.mockResolvedValueOnce(rows("Windows"));
    await loadUnifideckCache();
    const before601 = getGameStateVersion(601);

    mockCall.mockResolvedValueOnce(rows("Ghostship"));
    await loadUnifideckCache();
    expect(getGameStateVersion(601)).toBeGreaterThan(before601);
  });

  it("bumps the Steam-owned page when a group member's variant data changes", async () => {
    const rows = (entry: string) => [
      { ...variantRow(701, { disambiguators: [entry] }), steam_owned_app_id: 4242 },
      variantRow(702, { disambiguators: ["Linux"] }),
    ];
    mockCall.mockResolvedValueOnce(rows("Windows"));
    await loadUnifideckCache();
    const before = getGameStateVersion(4242);

    mockCall.mockResolvedValueOnce(rows("Ghostship"));
    await loadUnifideckCache();
    expect(getGameStateVersion(4242)).toBeGreaterThan(before);
  });

  it("carries the fields on the own-copy fallback beside a Steam-owned copy", async () => {
    mockCall.mockResolvedValueOnce([
      {
        ...variantRow(701, { disambiguators: ["Linux"], default_rank: 0 }, null),
        steam_owned_app_id: 4242,
      },
    ]);
    await loadUnifideckCache();
    const own = getGroupSiblings(701).find((s) => s.appId === 701);
    expect(own).toMatchObject({ disambiguators: ["Linux"], defaultRank: 0 });
  });
});

describe("rank decides among same-store group members", () => {
  beforeEach(() => {
    unifideckGameCache.clear();
    validThirdPartyCache.clear();
    setGroupDuplicatesEnabled(true);
  });

  const member = (appId: number, extra: Partial<UnifideckGameInput> = {}): UnifideckGameInput => ({
    appId,
    store: "epic",
    isInstalled: false,
    dedupeGroupId: "g",
    ...extra,
  });

  it("makes the better-ranked uninstalled member the primary", () => {
    updateUnifideckCache([member(1, { defaultRank: 1 }), member(2, { defaultRank: 0 })]);
    expect(isHiddenDuplicate(2)).toBe(false);
    expect(isHiddenDuplicate(1)).toBe(true);
  });

  it("makes the better-ranked installed member the primary", () => {
    updateUnifideckCache([
      member(1, { isInstalled: true, defaultRank: 1 }),
      member(2, { isInstalled: true, defaultRank: 0 }),
    ]);
    expect(isHiddenDuplicate(2)).toBe(false);
    expect(isHiddenDuplicate(1)).toBe(true);
  });

  it("lets an installed member with a worse rank beat an uninstalled better one", () => {
    updateUnifideckCache([
      member(1, { defaultRank: 0 }),
      member(2, { isInstalled: true, defaultRank: 9 }),
    ]);
    expect(isHiddenDuplicate(2)).toBe(false);
    expect(isHiddenDuplicate(1)).toBe(true);
  });

  it("still prefers the untagged member over a better-ranked Xbox One one", () => {
    updateUnifideckCache([
      member(1, { title: "Enlisted Xbox One", defaultRank: 0 }),
      member(2, { title: "Enlisted", defaultRank: 5 }),
    ]);
    expect(isHiddenDuplicate(2)).toBe(false);
    expect(isHiddenDuplicate(1)).toBe(true);
  });

  it("keeps the first installed copy across stores, whatever their ranks", () => {
    updateUnifideckCache([
      member(1, { store: "epic", isInstalled: true, defaultRank: 9 }),
      member(2, { store: "gamevault", isInstalled: true, defaultRank: 0 }),
    ]);
    expect(isHiddenDuplicate(1)).toBe(false);
    expect(isHiddenDuplicate(2)).toBe(true);
  });

  it("ranks among installed copies of the same store as the first installed one", () => {
    updateUnifideckCache([
      member(1, { store: "epic", isInstalled: true, defaultRank: 5 }),
      member(2, { store: "gamevault", isInstalled: true, defaultRank: 0 }),
      member(3, { store: "epic", isInstalled: true, defaultRank: 1 }),
    ]);
    expect(isHiddenDuplicate(3)).toBe(false);
    expect(isHiddenDuplicate(1)).toBe(true);
    expect(isHiddenDuplicate(2)).toBe(true);
  });

  it("keeps catalog order when nothing is ranked", () => {
    updateUnifideckCache([member(1), member(2)]);
    expect(isHiddenDuplicate(1)).toBe(false);
    expect(isHiddenDuplicate(2)).toBe(true);
  });

  it("decides by store priority before rank across stores", () => {
    updateUnifideckCache([
      member(1, { store: "amazon", defaultRank: 0 }),
      member(2, { store: "epic", defaultRank: 9 }),
    ]);
    expect(isHiddenDuplicate(2)).toBe(false);
    expect(isHiddenDuplicate(1)).toBe(true);
  });
});

describe("Microsoft access on the library cache (tile badges)", () => {
  beforeEach(() => {
    mockCall.mockReset();
  });

  it("reads Game Pass, Cloud and PC from a Microsoft row", async () => {
    mockCall.mockResolvedValueOnce([
      { app_id: 701, store: "microsoft", installed: false, store_game_id: "9A",
        tags: ["xcloud", "xbox_pc"], metadata: { game_pass: true } },
      { app_id: 702, store: "microsoft", installed: false, store_game_id: "9B",
        tags: ["xbox_pc"], metadata: { game_pass: false } },
    ]);
    await loadUnifideckCache();
    expect(getMicrosoftAccess(701)).toEqual({ gamePass: true, cloud: true, pc: true });
    expect(getMicrosoftAccess(702)).toEqual({ gamePass: false, cloud: false, pc: true });
  });

  it("another store's tags never give a Microsoft badge", async () => {
    mockCall.mockResolvedValueOnce([
      { app_id: 703, store: "itch", installed: false, store_game_id: "x",
        tags: ["xcloud"], metadata: { game_pass: true } },
    ]);
    await loadUnifideckCache();
    expect(getMicrosoftAccess(703)).toBeNull();
  });

  it("an install-state update keeps the badge", () => {
    updateUnifideckCache([{ appId: 704, store: "microsoft", isInstalled: false,
      microsoftAccess: { gamePass: false, cloud: true, pc: true } }]);
    updateSingleGameStatus({ appId: 704, store: "microsoft", isInstalled: true });
    expect(getMicrosoftAccess(704)).toEqual({ gamePass: false, cloud: true, pc: true });
  });
});
