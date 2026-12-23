/**
 * Native App-Details: Steam renders the game page for our shortcuts.
 *
 * Instead of hiding Steam's play bar and tabs and drawing a copy, we steer
 * Steam's own components with our data and our actions:
 *
 *  - Action button: Steam's, label from our state, click to our handlers.
 *  - Play bar row: Steam's, with our stats and status line in its middle and
 *    our cloud-save and Uninstall buttons beside Steam's controller and gear
 *    buttons.
 *  - Tabs: Steam's Your stuff (the default), then our Game info tab.
 *    Activity and Community are dropped: Steam has nothing for a shortcut.
 *    When the Decky Metadata plugin supplies the game's content, all four
 *    of Steam's stock tabs stay instead (see `decky-metadata.ts`).
 *  - Uninstall: in Steam's gear menu (app-context-menu-patch.ts).
 *
 * If Steam's action button or tabbed page cannot be found on this build,
 * nothing is patched and `AppDetailsPatch` keeps the legacy custom UI.
 * Findings and evidence: docs/feasibility/native-app-details.md.
 */
import { reportSurface } from "../../lib/steam-bridge/steam-modules/health";
import {
  cloneElement,
  isValidElement,
  type ReactElement,
  type ReactNode,
} from "react";
import {
  getNativeClasses,
  heroTopCss,
  patchActionButton,
  patchArtwork,
  patchTabbedPage,
  setActionRowDecorator,
  setPlaySectionDecorator,
  isPlaySectionPatched,
  setNativeAppDetailsActive,
  unpatchActionRow,
  type ActionRowProps,
  type NativeTab,
  type TabbedPageProps,
} from "../../lib/steam-bridge/native-app-details";
import { NativeActionHost } from "./NativeActionHost";
import { NativeAppButtons } from "./NativeAppButtons";
import { NativeCloudStatusRow } from "./NativeCloudStatusRow";
import { NativeGameInfoTab } from "./NativeGameInfoTab";
import { NativeStoreRow } from "./NativeStoreRow";
import { NativeAchievements } from "./NativeAchievements";
import { HeaderLatchNudge } from "./HeaderLatchNudge";
import { GameInfoTabAddon } from "./GameInfoTabAddon";
import { NativeStatusAndStats } from "./NativeStatusAndStats";

const LOG = "[Unifideck NativeDetails]";
const SURFACE = "native-app-details";
const COST =
  "Steam's own game page for our games (the legacy page is shown instead)";

function childList(children: ReactNode): ReactNode[] {
  if (Array.isArray(children)) return children;
  return children == null ? [] : [children];
}

/** Swap the stats element for ours and add our buttons to AppButtons. */
function decorateRow(
  row: ReactElement,
  _props: ActionRowProps,
  appId: number,
): ReactElement {
  const appButtons = getNativeClasses().details.AppButtons;
  const kids = childList((row.props as { children?: ReactNode }).children).map(
    (child) => {
      if (!isValidElement(child)) return child;
      const p = child.props as {
        statusPanelType?: unknown;
        overview?: object;
        className?: unknown;
        children?: ReactNode;
      };
      if (p.statusPanelType !== undefined && p.overview) {
        return (
          <NativeStatusAndStats
            key="unifideck-status-and-stats"
            appId={appId}
            overview={p.overview}
          />
        );
      }
      if (
        appButtons &&
        typeof p.className === "string" &&
        p.className.includes(appButtons)
      ) {
        return cloneElement(
          child,
          undefined,
          ...childList(p.children),
          <NativeAppButtons key="unifideck-app-buttons" appId={appId} />,
        );
      }
      return child;
    },
  );
  const decorated = cloneElement(row, undefined, ...kids);
  // This row exists only on our game pages, so the hero rule rides on it.
  const heroCss = heroTopCss();
  // Cloud saves are a button in AppButtons. Only on a build where that row
  // is not found do they fall back to a line: after the whole PlaySection
  // (decoratePlaySection), or here when that patch is not live either.
  return (
    <>
      {heroCss && <style key="unifideck-hero-top">{heroCss}</style>}
      {decorated}
      {!appButtons && !isPlaySectionPatched() && (
        <NativeCloudStatusRow appId={appId} />
      )}
    </>
  );
}

/** Without the button row, our cloud-save line right after Steam's
 *  PlaySection, as Steam's own. */
function decoratePlaySection(
  section: ReactElement,
  _props: ActionRowProps,
  appId: number,
): ReactElement {
  if (getNativeClasses().details.AppButtons) return section;
  return (
    <>
      {section}
      <NativeCloudStatusRow appId={appId} />
    </>
  );
}

const tabsCache = new WeakMap<NativeTab[], NativeTab[]>();
const deckyTabsCache = new WeakMap<NativeTab[], NativeTab[]>();

/** Your stuff stays Steam's (media, notes); our achievements go on top,
 *  where Steam puts its own. */
function withOurAchievements(tab: NativeTab, appId: number): NativeTab {
  if (!isValidElement(tab.content)) return tab;
  return {
    ...tab,
    content: cloneElement(
      tab.content,
      undefined,
      <HeaderLatchNudge key="unifideck-header-nudge" />,
      <NativeAchievements key="unifideck-achievements" appId={appId} />,
      (tab.content.props as { children?: ReactNode }).children,
    ),
  };
}

/** Steam's own Game info with the store's row under it. One child, as
 *  Steam's shell got, so the shell is not handed a list it did not expect. */
function withStoreRow(tab: NativeTab, appId: number): NativeTab {
  if (!isValidElement(tab.content)) return tab;
  return {
    ...tab,
    content: cloneElement(
      tab.content,
      undefined,
      <>
        {(tab.content.props as { children?: ReactNode }).children}
        <NativeStoreRow appId={appId} />
      </>,
    ),
  };
}

/** The tabs when Decky Metadata supplies the content: every one of Steam's,
 *  in Steam's order, plus only what is ours. */
export function deckyMetadataTabs(
  original: NativeTab[],
  appId: number,
): NativeTab[] {
  return original.map((tab) => {
    if (tab.id === "YourStuff") return withOurAchievements(tab, appId);
    if (tab.id === "GameInfo") return withStoreRow(tab, appId);
    return tab;
  });
}

/** Steam's Your stuff (with our achievements on top), the tab the page
 *  opens on, then our Game info. */
export function decorateTabs(
  props: TabbedPageProps,
  overview: { appid: number },
  deckyMetadata: boolean,
): TabbedPageProps {
  const original = props.tabs ?? [];
  const appId = overview.appid;
  if (deckyMetadata) {
    let stock = deckyTabsCache.get(original);
    if (!stock) {
      stock = deckyMetadataTabs(original, appId);
      deckyTabsCache.set(original, stock);
    }
    // `activeTab` stays Steam's choice: every tab it can name is there.
    return { ...props, tabs: stock };
  }
  let tabs = tabsCache.get(original);
  if (!tabs) {
    const info = original.find((t) => t.id === "GameInfo");
    const yourStuff = original.find((t) => t.id === "YourStuff");
    if (!info) return props;
    const body = <NativeGameInfoTab appId={appId} overview={overview} />;
    const ours: NativeTab = {
      ...info,
      // Steam's compat icon beside the title, from our category.
      renderTabAddon: () => <GameInfoTabAddon appId={appId} />,
      // Keep Steam's content shell (section wrapper, error boundary).
      content: isValidElement(info.content)
        ? cloneElement(info.content, undefined, body)
        : body,
    };
    // Your stuff first, then Game info (user's order). Your stuff is also
    // the tab the page opens on (see activeTab below).
    tabs = yourStuff ? [withOurAchievements(yourStuff, appId), ours] : [ours];
    tabsCache.set(original, tabs);
  }
  // Open on the first tab (Your stuff), unless the route names one of ours.
  const activeTab = tabs.some((t) => t.id === props.activeTab)
    ? props.activeTab
    : tabs[0].id;
  return { ...props, tabs, activeTab };
}

/**
 * Install every native App-Details patch. Returns the disposer, or `null`
 * when a required seam is missing (the legacy UI then stays in charge).
 */
export function startNativeAppDetails(): (() => void) | null {
  let unpatchButton: (() => void) | null = null;
  let unpatchTabs: (() => void) | null = null;
  try {
    unpatchButton = patchActionButton((element, appId) => (
      <NativeActionHost
        element={element as ReactElement<{ overview?: object }>}
        appId={appId}
      />
    ));
    if (!unpatchButton) {
      reportSurface(SURFACE, "off", { detail: "action button", cost: COST });
      return null;
    }
    unpatchTabs = patchTabbedPage(decorateTabs);
    if (!unpatchTabs) {
      reportSurface(SURFACE, "off", { detail: "tabbed page", cost: COST });
      unpatchButton();
      return null;
    }
  } catch (e) {
    console.error(`${LOG} install failed; using the legacy game page:`, e);
    reportSurface(SURFACE, "off", { detail: String(e), cost: COST });
    unpatchTabs?.();
    unpatchButton?.();
    return null;
  }
  // Optional: our art laid out as Steam lays out a Steam game's (hero
  // height, logo position). A miss only costs that.
  let unpatchArtwork: (() => void) | null = null;
  try {
    unpatchArtwork = patchArtwork();
    reportSurface(
      "native-artwork",
      unpatchArtwork ? "ok" : "off",
      unpatchArtwork
        ? {}
        : { detail: "library asset store", cost: "Steam-game logo position" },
    );
  } catch (e) {
    console.warn(`${LOG} artwork layout left stock:`, e);
    reportSurface("native-artwork", "off", {
      detail: String(e),
      cost: "Steam-game logo position",
    });
  }
  setActionRowDecorator(decorateRow);
  setPlaySectionDecorator(decoratePlaySection);
  setNativeAppDetailsActive(true);
  reportSurface(SURFACE, "ok");
  console.log(`${LOG} active`);
  const button = unpatchButton;
  const tabs = unpatchTabs;
  return () => {
    setNativeAppDetailsActive(false);
    unpatchArtwork?.();
    setActionRowDecorator(null);
    setPlaySectionDecorator(null);
    unpatchActionRow();
    tabs();
    button();
  };
}
