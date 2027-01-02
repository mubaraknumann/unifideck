// @vitest-environment jsdom
/**
 * stage-toast: an achievement payload becomes a Steam-style card (image,
 * name, store logo, "Game · Store"); every other payload stays a text toast.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";

const { toast } = vi.hoisted(() => ({ toast: vi.fn() }));
vi.mock("@decky/api", () => ({ toaster: { toast } }));
// Steam's React is not loadable under jsdom; a plain element record is
// enough to read the props the toast was given.
vi.mock("react", () => ({
  useReducer: () => [0, () => undefined],
  useEffect: () => undefined,
  createElement: (type: unknown, props: unknown, child?: unknown) => ({
    type,
    props,
    child,
  }),
}));
vi.mock("../components/shared/StoreIcon", () => ({
  StoreIcon: () => null,
}));
vi.mock("../components/shared/UnifideckIcon", () => ({
  UnifideckIcon: "unifideck-mark",
}));
vi.mock("./toast-action", () => ({
  resolveToastAction: (action: unknown) => (action ? () => undefined : null),
}));
// Steam's own icon component lives in Steam's bundle, absent under jsdom;
// a stand-in records the props it would get.
const SteamIcon = vi.hoisted(() => () => null);
vi.mock("../lib/steam-bridge/native-app-details", () => ({
  getAchievementIcon: () => SteamIcon,
  getAppImage: () => "steam-app-image",
  AppAssetType: { Icon: 4 },
}));

import { showStageToast } from "./stage-toast";

describe("showStageToast", () => {
  beforeEach(() => toast.mockClear());

  it("draws a card: game in the header beside the store logo, name below, Steam's icon", () => {
    showStageToast({
      i18n_key: "toasts.achievementName",
      i18n_title_key: "toasts.header.achievement",
      game_title: "9 Kings (Game Preview)",
      achievement: {
        name: "Chainsaw Go Brrrrrrrrr",
        icon: "https://images-eds-ssl.xboxlive.com/image?url=abc",
        store: "microsoft",
        rarity: 9.54,
      },
    });
    expect(toast).toHaveBeenCalledTimes(1);
    const data = toast.mock.calls[0][0];
    // Names from the store are not cut to the 16-character text budget.
    expect(data.title).toBe("9 Kings (Game Preview)");
    expect(data.body).toBe("Chainsaw Go Brrrrrrrrr");
    // Steam's icon component draws the image; its rare rule gets the share.
    expect(data.logo.child.type).toBe(SteamIcon);
    expect(data.logo.child.props.globalUnlockPercentage).toBe(9.54);
    expect(data.logo.child.props.unlocked).toBe(true);
    expect(data.logo.child.props.achievement.icon_achieved).toBe(
      "https://images-eds-ssl.xboxlive.com/image?url=abc",
    );
    expect(data.icon).toBeTruthy();
  });

  it("shows the store logo once, in the header, when there is no image", () => {
    showStageToast({
      game_title: "BioShock 2",
      achievement: { name: "Daddy's Home", icon: "", store: "gog" },
    });
    const data = toast.mock.calls[0][0];
    expect(data.title).toBe("BioShock 2");
    expect(data.body).toBe("Daddy's Home");
    expect(data.icon.props.store).toBe("gog");
    expect(data.logo.child.child.type).toBe("unifideck-mark");
  });

  it("names the store in the header only when there is no game title", () => {
    showStageToast({
      game_title: "",
      achievement: { name: "Quartermaster", icon: "", store: "microsoft" },
    });
    expect(toast.mock.calls[0][0].title).toBe("Xbox");
  });

  it("keeps a plain toast for everything else", () => {
    showStageToast({
      i18n_key: "toasts.achievementName",
      i18n_title_key: "toasts.header.achievement",
    });
    const data = toast.mock.calls[0][0];
    expect(data.logo.child.child.type).toBe("unifideck-mark");
  });

  it("always has a picture and an icon, as Steam's toasts do", () => {
    showStageToast({ i18n_key: "a", i18n_title_key: "b" });
    showStageToast({ i18n_key: "a", i18n_title_key: "b", severity: "error" });
    const [info, error] = toast.mock.calls.map(([data]) => data);
    for (const data of [info, error]) {
      expect(data.logo).toBeTruthy();
      expect(data.icon).toBeTruthy();
    }
    expect(error.icon.type).not.toBe(info.icon.type);
  });

  it("shows the icon of the game it is about, from our shortcut only", () => {
    const shortcut = {
      appid: 7,
      display_name: "Calico",
      BIsShortcut: () => true,
    };
    let icon: string | null = "icon";
    // Steam replaces the overview when the icon has loaded.
    const loaded = { ...shortcut };
    const owned = { appid: 6, display_name: "Calico", BIsShortcut: () => false };
    vi.stubGlobal("appStore", {
      allApps: [owned, shortcut],
      GetAppOverviewByAppID: (id: number) => (id === 7 ? loaded : null),
      GetIconURLForApp: () => icon,
    });
    showStageToast({ i18n_key: "a", i18n_title_key: "b", game_title: "Calico" });
    showStageToast({ i18n_key: "a", i18n_title_key: "b", game_title: "Gone" });
    const [known, unknown] = toast.mock.calls.map(([data]) => data.logo);
    expect(known.props.appId).toBe(7);
    // Steam's store breaks a class component that is in the toast's data, so
    // Steam's image only appears once our own component is rendered.
    expect(JSON.stringify(known)).not.toContain("steam-app-image");
    const image = known.type(known.props).child;
    expect(image.type).toBe("steam-app-image");
    expect(image.props.app).toBe(loaded);
    // A game with no icon gets our mark, not Steam's blank square.
    icon = null;
    expect(known.type(known.props).child.child.type).toBe("unifideck-mark");
    vi.unstubAllGlobals();
    expect(unknown.child.child.type).toBe("unifideck-mark");
  });

  it("puts the action's label in the body, which every pop-up draws", () => {
    showStageToast({
      i18n_key: "toasts.launcher.cloudSyncUpFailed",
      i18n_title_key: "toasts.header.cloudSaves",
      action: { verb: "x", args: [], i18n_label_key: "toasts.actions.retrySync" },
    });
    const data = toast.mock.calls[0][0];
    expect(data.body).toContain(" · ");
    expect(data.subtext).toBeUndefined();
  });
});
