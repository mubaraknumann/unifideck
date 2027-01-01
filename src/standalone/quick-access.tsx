/** Unifideck's own tab in Steam's Quick Access menu. */
import { ErrorBoundary } from "@decky/ui";
import type { ReactNode } from "react";
import {
  afterPatch,
  createReactTreePatcher,
  findInReactTree,
} from "../lib/steam-bridge/kit";
import { findClassMap, viteModules } from "../lib/steam-bridge/steam-modules";
import { steamReactRoot } from "./react-root";

/** Steam's own tabs use small numbers, Decky's uses 999. */
const TAB_KEY = 21828;

interface QuickAccessTab {
  key: number;
  title: ReactNode;
  tab: ReactNode;
  panel: ReactNode;
  unifideck?: boolean;
}

interface Menu {
  type: unknown;
}

export interface TabContent {
  title: ReactNode;
  icon: ReactNode;
  content: ReactNode;
}

/** Add the tab to a tab list once. */
export function addTab(tabs: QuickAccessTab[], tab: QuickAccessTab): void {
  if (!tabs.some((t) => t?.unifideck)) tabs.push({ ...tab, unifideck: true });
}

/** Steam keeps a tab list between renders, so leaving means removing it. */
export function removeTab(tabs: QuickAccessTab[]): void {
  const at = tabs.findIndex((t) => t?.unifideck);
  if (at >= 0) tabs.splice(at, 1);
}

function findMenus(): Menu[] {
  const found = viteModules
    .candidates()
    .map((c) => c.value as Menu)
    .filter((v) => {
      try {
        return /`QuickAccessMenu(BrowserView|Embedded)`/.test(String(v?.type));
      } catch {
        return false;
      }
    });
  return [...new Set(found)];
}

export function mountQuickAccessTab(content: TabContent): () => void {
  const menus = findMenus();
  if (!menus.length) throw new Error("Steam's Quick Access menu not found");
  const { Title } = findClassMap(["QuickAccessMenu", "TabGroupPanel", "Title"]);
  const tab: QuickAccessTab = {
    key: TAB_KEY,
    title: <div className={Title}>{content.title}</div>,
    tab: content.icon,
    panel: (
      <ErrorBoundary>
        <div data-unifideck-qam>{content.content}</div>
      </ErrorBoundary>
    ),
  };
  let active = true;
  const lists = new Set<QuickAccessTab[]>();
  /* Steam's React tree has no published types. */
  /* eslint-disable @typescript-eslint/no-explicit-any */
  const handler = createReactTreePatcher(
    [
      (tree: any) =>
        findInReactTree(tree, (n: any) => n?.props?.onFocusNavDeactivated),
    ] as any,
    (_args: unknown[], tree: any) => {
      const holder: any =
        active &&
        findInReactTree(tree, (n: any) => Array.isArray(n?.props?.tabs));
      if (holder) {
        addTab(holder.props.tabs, tab);
        lists.add(holder.props.tabs);
      }
      return tree;
    },
  );
  const patches = menus.map((menu) =>
    afterPatch(menu as any, "type", handler as any),
  );
  // A menu that is already on screen keeps its old function until swapped.
  const root = steamReactRoot();
  for (const menu of menus) {
    const fiber: any =
      root && findInReactTree(root as any, (n: any) => n?.elementType === menu);
    if (!fiber) continue;
    fiber.type = menu.type;
    if (fiber.alternate) fiber.alternate.type = menu.type;
  }
  return () => {
    active = false;
    lists.forEach(removeTab);
    lists.clear();
    patches.forEach((p) => p.unpatch());
  };
}
