/**
 * app-context-menu-patch — inject "Change executable…" and "Uninstall" into
 * the native game context menu (the gear / right-click menu with Add to
 * Favorites, Manage, Properties…).
 *
 * Uninstall lives here because that is where Steam puts its own: the native
 * game page has no trash button. It is offered for every INSTALLED
 * Unifideck shortcut and opens the same confirmation as before.
 *
 * Technique ported from decky-steamgriddb's `contextMenuPatch.tsx`: resolve the
 * `LibraryContextMenu` component, `afterPatch` its `render` (+ the inner
 * `type.render` / `shouldComponentUpdate`), and splice a `MenuItem` in just
 * before the "Properties…" entry. Proven robust across Steam client versions.
 *
 * GATING: the item is added only for an INSTALLED Unifideck shortcut whose
 * store supports an executable override (gog / amazon / epic). Regular Steam
 * games — and unsupported stores (Microsoft xCloud) — are left untouched. The
 * patch only ADDS a menu item; it never mutates the overview or launch routing.
 */
import { MenuItem, showModal } from "@decky/ui";
import { createElement } from "react";
import {
  afterPatch,
  fakeRenderComponent,
  findInReactTree,
  findInTree,
  type Patch,
} from "./kit";
import {
  findModuleWithExport,
  getBackend,
  isClassComponent,
  viteModules,
} from "./steam-modules";
import { reportSurface } from "./steam-modules/health";
import i18n from "i18next";
import { getUnifideckGame } from "../library-filters";
import { storeHasCapability } from "../../hooks/useStoreCapability";
import { ChangeExecutableModal } from "../../components/modals/ChangeExecutableModal";
import { UninstallFlowModal } from "../../components/modals/UninstallFlowModal";

/** Stable keys so re-renders can dedupe our injected items. */
const MENU_ITEM_KEY = "unifideck-change-exe";
const UNINSTALL_ITEM_KEY = "unifideck-uninstall";
const OUR_KEYS = new Set([MENU_ITEM_KEY, UNINSTALL_ITEM_KEY]);

export interface AppContextMenuPatchHandle {
  unpatch: () => void;
}

/** A Unifideck shortcut that supports an exe override, or null. */
function eligible(appId: number): {
  store: string;
  gameId: string;
} | null {
  const game = getUnifideckGame(appId);
  if (
    !game ||
    !game.storeGameId ||
    !game.isInstalled ||
    // The backend's list (`supports_exe_override`), not a copy kept here.
    !storeHasCapability(game.store, "supports_exe_override")
  ) {
    return null;
  }
  return { store: game.store, gameId: game.storeGameId };
}

function openModal(appId: number): void {
  const g = eligible(appId);
  if (!g) return;
  const overview = (
    window as unknown as {
      appStore?: {
        GetAppOverviewByAppID?: (
          id: number,
        ) => { display_name?: string } | null;
      };
    }
  ).appStore?.GetAppOverviewByAppID?.(appId);
  const title = overview?.display_name ?? g.gameId;
  showModal(
    createElement(ChangeExecutableModal, {
      store: g.store,
      gameId: g.gameId,
      gameTitle: String(title),
      closeModal: () => {},
    }),
  );
}

/** An installed Unifideck shortcut, which the menu may uninstall. */
function canUninstall(appId: number): boolean {
  return !!getUnifideckGame(appId)?.isInstalled;
}

/** Insert an item before "Properties…" (matched by its onSelected source). */
function spliceItem(children: unknown[], node: unknown): void {
  const propsIdx = children.findIndex((item) =>
    findInReactTree(
      item,
      (x: { onSelected?: { toString(): string } }) =>
        !!x?.onSelected && x.onSelected.toString().includes("AppProperties"),
    ),
  );
  if (propsIdx >= 0) children.splice(propsIdx, 0, node);
  else children.push(node);
}

function changeExeItem(appId: number): unknown {
  return createElement(
    MenuItem,
    { key: MENU_ITEM_KEY, onSelected: () => openModal(appId) },
    i18n.t("play.exe.menuItem"),
  );
}

function uninstallItem(appId: number): unknown {
  return createElement(
    MenuItem,
    {
      key: UNINSTALL_ITEM_KEY,
      tone: "destructive",
      onSelected: () => showModal(createElement(UninstallFlowModal, { appId })),
    },
    i18n.t("gameInfoPanel.buttons.uninstall"),
  );
}

/** Drop previously-injected items so a re-render can't duplicate them. */
function dedupe(children: unknown[]): void {
  for (let i = children.length - 1; i >= 0; i--) {
    const key = (children[i] as { key?: string } | null)?.key;
    if (key && OUR_KEYS.has(key)) children.splice(i, 1);
  }
}

/** Re-resolve the appid from the menu's OWN React tree (not a stale closure).
 *
 * The outer-render `appId` is captured once (the first menu ever opened), so
 * trusting it would make every game's menu act on that first game. Mirror
 * decky-steamgriddb: prefer a child whose owner carries a *different* overview
 * appid, then any `app.appid` in the tree, falling back to the closure value.
 */
function resolveItemsAppId(
  menuItems: unknown[],
  fallbackAppId: number,
): number {
  const items = menuItems as Array<{
    _owner?: { pendingProps?: { overview?: { appid?: number } } };
  }>;
  const parent = items.find((x) => {
    const a = x?._owner?.pendingProps?.overview?.appid;
    return !!a && a !== fallbackAppId;
  });
  const parentAppId = parent?._owner?.pendingProps?.overview?.appid;
  if (parentAppId) return parentAppId;
  const found = findInTree(
    menuItems,
    (x: { app?: { appid?: number } }) => !!x?.app?.appid,
    { walkable: ["props", "children"] },
  );
  return found?.app?.appid ?? fallbackAppId;
}

/** Dedupe, re-resolve the per-menu appid, and (if eligible) splice our item.
 *
 * This is the single choke point for adding the item — every patched render
 * path routes through here so the appid is ALWAYS resolved from the live menu
 * (fixing the "every game shows Fallout NV" stale-closure bug).
 */
function patchMenuItems(menuItems: unknown[], fallbackAppId: number): void {
  dedupe(menuItems);
  const appId = resolveItemsAppId(menuItems, fallbackAppId);
  if (eligible(appId)) spliceItem(menuItems, changeExeItem(appId));
  if (canUninstall(appId)) spliceItem(menuItems, uninstallItem(appId));
}

/** Heuristic that this is the app context menu (vs a screenshot/other menu). */
function isAppContextMenu(items: unknown): boolean {
  if (!Array.isArray(items) || !items.length) return false;
  return !!findInReactTree(
    items,
    (x: { props?: { onSelected?: { toString(): string } } }) =>
      !!x?.props?.onSelected &&
      x.props.onSelected.toString().includes("launchSource"),
  );
}

/** Resolve the menu's appid across client versions (overview → app.appid). */
function resolveAppId(component: {
  _owner?: { pendingProps?: { overview?: { appid?: number } } };
  props?: { children?: unknown };
}): number {
  const fromOwner = component?._owner?.pendingProps?.overview?.appid;
  if (fromOwner) return fromOwner;
  const found = findInTree(
    component?.props?.children,
    (x: { app?: { appid?: number } }) => !!x?.app?.appid,
    { walkable: ["props", "children"] },
  );
  return found?.app?.appid ?? 0;
}

/**
 * The `LibraryContextMenu` class component, or null if Steam changed it.
 *
 * Webpack: the sibling export (renders it with `navigator:`) of the module
 * holding `().LibraryContextMenu`, fake-rendered to reach the class.
 * Vite: that string is gone; the class is the one whose own source builds
 * both the Play item (`launchSource`) and Properties (`AppProperties`)
 * (verified live 2026-12-02: one class).
 */
function resolveLibraryContextMenu(): {
  prototype: Record<string, unknown>;
} | null {
  if (getBackend() === "vite") {
    const hit = viteModules.only(
      viteModules.findBySource(
        ["launchSource", "AppProperties"],
        isClassComponent,
      ),
    );
    return hit && isClassComponent(hit.value) ? hit.value : null;
  }
  try {
    const mod = findModuleWithExport(
      ["LibraryContextMenu"],
      (e) =>
        !!(e as { toString?: () => string })?.toString &&
        String(e).includes("().LibraryContextMenu"),
    );
    const sibling = Object.values(mod ?? {}).find(
      (s: unknown) =>
        typeof (s as { toString?: () => string })?.toString === "function" &&
        (s as { toString: () => string }).toString().includes("navigator:"),
    );
    if (!sibling) return null;
    return (
      (fakeRenderComponent<{ type?: { prototype: Record<string, unknown> } }>(
        sibling as () => unknown,
      ).type as { prototype: Record<string, unknown> } | undefined) ?? null
    );
  } catch (e) {
    console.error("[Unifideck] LibraryContextMenu resolve failed:", e);
    return null;
  }
}

/**
 * Patch the native game context menu to add "Change executable…". Returns a
 * handle whose `unpatch()` removes it (called on plugin teardown). A no-op
 * handle is returned if Steam's menu component can't be located.
 */
export function applyAppContextMenuPatch(): AppContextMenuPatchHandle {
  const LibraryContextMenu = resolveLibraryContextMenu();
  if (!LibraryContextMenu) {
    reportSurface("game-context-menu", "off", {
      detail: "LibraryContextMenu",
      cost: '"Change executable…" and "Uninstall" in the game menu',
    });
    return { unpatch: () => undefined };
  }
  reportSurface("game-context-menu", "ok");

  let inner: Patch | undefined;
  const outer = afterPatch(
    LibraryContextMenu.prototype,
    "render",
    (_args: unknown[], component: unknown) => {
      // Fallback appid for THIS render; the real one is re-resolved per-menu
      // inside patchMenuItems (the closure value goes stale across opens).
      const appId = resolveAppId(
        component as Parameters<typeof resolveAppId>[0],
      );
      if (!inner) {
        inner = afterPatch(
          component as object,
          "type",
          (_a: unknown[], ret: unknown) => {
            const proto = (
              ret as { type?: { prototype?: Record<string, unknown> } }
            )?.type?.prototype;
            if (!proto) return ret;
            afterPatch(proto, "render", (_b: unknown[], ret2: unknown) => {
              const menuItems = (ret2 as { props?: { children?: unknown[] } })
                ?.props?.children?.[0];
              if (!isAppContextMenu(menuItems)) return ret2;
              try {
                patchMenuItems(menuItems as unknown[], appId);
              } catch (e) {
                console.error("[Unifideck] context-menu splice failed:", e);
              }
              return ret2;
            });
            afterPatch(
              proto,
              "shouldComponentUpdate",
              (args: unknown[], shouldUpdate: unknown) => {
                const next = (args?.[0] as { children?: unknown })?.children;
                if (Array.isArray(next)) {
                  try {
                    dedupe(next); // always clear stale, even when not updating
                    if (shouldUpdate === true) patchMenuItems(next, appId);
                  } catch {
                    /* wrong menu — leave it */
                  }
                }
                return shouldUpdate;
              },
            );
            return ret;
          },
        );
      } else {
        // Subsequent opens: the inner patch is bound to the FIRST menu's
        // component prototype and may not fire for this one — splice directly
        // so the item reliably appears (fixes the "randomly disappears" bug).
        try {
          const children = (component as { props?: { children?: unknown } })
            ?.props?.children;
          if (Array.isArray(children)) patchMenuItems(children, appId);
        } catch (e) {
          console.error("[Unifideck] context-menu else-splice failed:", e);
        }
      }
      return component;
    },
  );

  return {
    unpatch: () => {
      try {
        outer?.unpatch();
        inner?.unpatch();
      } catch (e) {
        console.error("[Unifideck] context-menu unpatch failed:", e);
      }
    },
  };
}
