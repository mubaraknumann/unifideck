/** Puts Unifideck into Steam, part by part, and can take it all out again. */
import { startUnifideck } from "../app/start-unifideck";
import { runFullCleanup } from "../services/full-cleanup";
import { STANDALONE_ACTIVE_KEY } from "../platform/active-host";
import { askAboutPlugin } from "./DeletePluginModal";
import { reportLastInstall } from "./installer";
import { mountQuickAccessTab } from "./quick-access";
import { disposeRouter, routerKind } from "./router";
import { mountToasts } from "./toasts";

type Undo = () => void;

/** Mount one part. Without it the user loses `cost`, and the log says so. */
function part(
  name: string,
  cost: string,
  mountPart: () => Undo,
  undo: Undo[],
): string {
  try {
    undo.push(mountPart());
    return "ok";
  } catch (e) {
    console.error(`[Unifideck] ${name} is off, no ${cost}:`, e);
    return "off";
  }
}

export function mount(build: string): Record<string, string> {
  localStorage.setItem(STANDALONE_ACTIVE_KEY, "1");
  const undo: Undo[] = [];
  const toasts = part("toasts", "messages from Unifideck", mountToasts, undo);
  const unifideck = startUnifideck();
  const quickAccess = part(
    "Quick Access tab",
    "settings and downloads panel",
    () =>
      mountQuickAccessTab({
        title: unifideck.titleView,
        icon: unifideck.icon,
        content: unifideck.content,
      }),
    undo,
  );
  undo.push(reportLastInstall());
  (window as unknown as Record<string, unknown>).__unifideckStandalone = {
    build,
    // For `unifideck-host uninstall`, which has no UI of its own.
    cleanUp: runFullCleanup,
    askAboutPlugin: () => {
      askAboutPlugin();
      return true;
    },
    dismount: () => {
      for (const step of [unifideck.onDismount, ...undo, disposeRouter]) {
        try {
          step();
        } catch (e) {
          console.warn("[Unifideck] could not remove a part:", e);
        }
      }
      delete (window as unknown as Record<string, unknown>)
        .__unifideckStandalone;
    },
  };
  return { toasts, quickAccess, router: routerKind() };
}
