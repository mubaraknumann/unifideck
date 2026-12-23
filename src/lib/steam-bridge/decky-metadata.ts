/**
 * Working beside the Decky Metadata plugin.
 *
 * Decky Metadata (https://github.com/beallio/Decky-Metadata) makes Steam's
 * OWN game page work for a shortcut: while such a page is open it answers
 * Steam's "is this a shortcut?" with no, and it feeds Steam's stores the
 * description, news, community posts and controller layouts of the matched
 * game. For a game it holds a record for, Steam's stock Activity, Community
 * and Game info tabs therefore have real content, and replacing them with
 * ours only hides it.
 *
 * This module answers one question, `isDeckyMetadataHandling(appId)`. Its
 * callers then leave the page's content to Steam and Decky Metadata, and
 * keep only what is ours: the action button, Uninstall, cloud saves, stats,
 * store achievements and the store's own links.
 *
 * Read-only. Nothing is written to the other plugin's state, and any shape
 * we do not recognise means "not handling", which is our stock behaviour.
 */
import { useCallback, useSyncExternalStore } from "react";
import { toUnsignedAppId } from "./appid";

/** `name` in Decky Metadata's plugin.json, as Decky Loader lists it. */
const PLUGIN_NAME = "Decky Metadata";
/** Where Decky Metadata keeps its records (its `src/steam/core.ts`). */
const RUNTIME_KEY = "__deckyMetadataCompatibilityRuntime";
/** Set on Steam's activity store while its patches are installed. */
const PATCH_MARKER = "__deckyNativeActivityPatched";
/** How long the "is the plugin running" answer is reused. The getters that
 *  ask run on every details read, and the loader builds a new state object
 *  each time it is asked. */
const ACTIVE_TTL_MS = 1000;
/** How often an open game page looks for a record that arrived or left. */
const POLL_MS = 1000;

interface MetadataRecord {
  steam_appid?: unknown;
  description?: unknown;
}

interface LoaderEntry {
  name?: unknown;
}

interface Host {
  [RUNTIME_KEY]?: { metadataCache?: Record<string, MetadataRecord> };
  appActivityStore?: { [PATCH_MARKER]?: unknown };
  DeckyPluginLoader?: {
    deckyState?: {
      publicState?: () => {
        plugins?: LoaderEntry[];
        disabledPlugins?: LoaderEntry[];
      };
    };
  };
}

const host = (): Host => globalThis as unknown as Host;

let activeAnswer: { value: boolean; at: number } | null = null;

const lists = (entries: LoaderEntry[] | undefined): boolean =>
  Array.isArray(entries) && entries.some((p) => p?.name === PLUGIN_NAME);

function readActive(): boolean {
  try {
    const state = host().DeckyPluginLoader?.deckyState?.publicState?.();
    if (Array.isArray(state?.plugins)) {
      return lists(state.plugins) && !lists(state.disabledPlugins);
    }
  } catch {
    // Loader internals moved; fall back to the plugin's own mark.
  }
  return host().appActivityStore?.[PATCH_MARKER] === true;
}

/** Whether Decky Metadata is installed, enabled and loaded. Its records
 *  outlive it on the global object, so a record alone proves nothing. */
function isPluginActive(): boolean {
  const now = Date.now();
  // `abs`: a console waking from sleep can set its clock back, and an answer
  // "from the future" would otherwise be kept until the clock caught up.
  if (!activeAnswer || Math.abs(now - activeAnswer.at) >= ACTIVE_TTL_MS) {
    activeAnswer = { value: readActive(), at: now };
  }
  return activeAnswer.value;
}

/**
 * Whether Decky Metadata supplies this shortcut's page content. Only for a
 * record with something to show: marking a game Finished also makes one.
 */
export function isDeckyMetadataHandling(appId: number): boolean {
  try {
    const record =
      host()[RUNTIME_KEY]?.metadataCache?.[String(toUnsignedAppId(appId))];
    if (!record) return false;
    const hasContent =
      Number(record.steam_appid) > 0 ||
      (typeof record.description === "string" && record.description !== "");
    return hasContent && isPluginActive();
  } catch {
    return false;
  }
}

/**
 * The same answer, live: Decky Metadata looks a game up the first time its
 * page opens, so its record often arrives while the page is on screen.
 * `null` (not one of our games) is always false and polls nothing.
 */
export function useDeckyMetadataHandling(appId: number | null): boolean {
  const subscribe = useCallback(
    (onChange: () => void) => {
      if (appId == null) return () => {};
      const timer = setInterval(onChange, POLL_MS);
      return () => clearInterval(timer);
    },
    [appId],
  );
  return useSyncExternalStore(
    subscribe,
    () => appId != null && isDeckyMetadataHandling(appId),
  );
}

/** For tests: forget the cached "is the plugin running" answer. */
export function _resetDeckyMetadata(): void {
  activeAnswer = null;
}
