/**
 * Wraps `SteamClient.Downloads.*` so Steam's buttons and drags on our rows
 * reach our backend (see `actions.ts` for the routing).
 *
 * Last line of defence: a call carrying any non-Steam shortcut appid that is
 * not one of our rows (a row that just went away, say) is dropped rather
 * than passed to Steam's native download queue.
 */
import { patchSlot } from "../native-app-details/slot-patch";
import { routeDownloadsCall, type RouteContext } from "./actions";
import { showToast } from "../../../services/show-toast";
import { headerText, toastText } from "../../../services/toast-text";

/** A press on Steam's Downloads page that we could not carry out must
 *  say so: the row would otherwise just sit there unchanged. */
function reportActionFailed(): void {
  showToast({
    title: headerText("toasts.header.download"),
    body: toastText("toasts.actionFailed"),
    duration: 6000,
    severity: "error",
  });
}

const NON_STEAM_APP_TYPE = 1073741824;
/** Methods that take an appid first. */
const APPID_FIRST = /AppUpdate|DownloadList|QueueIndex|LaunchOnUpdate/;
/** Registration methods are never wrapped: they carry no appid and Steam's
 *  store calls them once at boot. */
const SKIP = /^(Register|Unregister)/;

type AnyFn = (...args: unknown[]) => unknown;

function isShortcutAppId(appid: unknown): boolean {
  const n = Number(appid);
  if (!Number.isFinite(n) || n <= 0) return false;
  try {
    const store = (
      window as unknown as {
        appStore?: {
          GetAppOverviewByAppID?: (id: number) => { app_type?: number } | null;
        };
      }
    ).appStore;
    return store?.GetAppOverviewByAppID?.(n)?.app_type === NON_STEAM_APP_TYPE;
  } catch {
    return false;
  }
}

/** Log line for every call we answer. Never the full arguments of Steam's
 *  own calls: those are Steam's business. */
function note(method: string, args: unknown[], how: string): void {
  console.log(
    `[Unifideck SteamDownloads] ${method}(${String(args[0])}) → ${how}`,
  );
}

export function installActionShim(
  downloads: Record<string, unknown>,
  context: () => RouteContext,
): () => void {
  const disposers: Array<() => void> = [];
  for (const method of Object.keys(downloads)) {
    if (SKIP.test(method) || typeof downloads[method] !== "function") continue;
    try {
      disposers.push(
        patchSlot<AnyFn>(
          downloads,
          method,
          (original) =>
            function (this: unknown, ...args: unknown[]) {
              let route;
              try {
                route = routeDownloadsCall(method, args, context());
              } catch (e) {
                console.error(
                  `[Unifideck SteamDownloads] routing ${method} failed:`,
                  e,
                );
                route = { kind: "native" as const, args };
              }
              if (route.kind === "ours") {
                note(method, args, "unifideck");
                return route.run().catch((e) => {
                  console.error(
                    `[Unifideck SteamDownloads] ${method} failed:`,
                    e,
                  );
                  reportActionFailed();
                });
              }
              if (route.kind === "both") {
                void route.run().catch((e) => {
                  console.error(
                    `[Unifideck SteamDownloads] ${method} failed:`,
                    e,
                  );
                  reportActionFailed();
                });
              }
              if (APPID_FIRST.test(method) && isShortcutAppId(route.args[0])) {
                note(method, route.args, "dropped (shortcut appid)");
                return Promise.resolve();
              }
              return original.apply(this, route.args);
            },
        ),
      );
    } catch (e) {
      console.warn(
        `[Unifideck SteamDownloads] cannot wrap Downloads.${method}:`,
        e,
      );
    }
  }
  return () => {
    for (const d of disposers.reverse()) d();
  };
}
