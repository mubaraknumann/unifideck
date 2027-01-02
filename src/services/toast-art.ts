/**
 * toast-art — the two pictures every Steam toast has: a 40px logo on the
 * left and a 13px icon beside the title.
 *
 * As in Steam's own toasts, the logo is the game's icon when the toast is
 * about a game, and the sender's mark when it is not. The icon says what
 * kind of message it is. Steam's toast template sizes the icon but not the
 * logo, so a logo must fill its box itself.
 */
import {
  createElement,
  useEffect,
  useReducer,
  type CSSProperties,
  type FC,
  type ReactElement,
  type ReactNode,
} from "react";
import {
  FaCheckCircle,
  FaExclamationTriangle,
  FaInfoCircle,
} from "react-icons/fa";
import { UnifideckIcon } from "../components/shared/UnifideckIcon";
import {
  AppAssetType,
  getAppImage,
} from "../lib/steam-bridge/native-app-details";
import { UI } from "../lib/ui-colors";
import { STANDALONE } from "../platform/build";

export type ToastSeverity = "success" | "warning" | "error";

/** Steam's size and offset for its own logo in a toast. */
const MARK_STYLE: CSSProperties = {
  boxSizing: "content-box",
  width: 36,
  height: 36,
  padding: 2,
  transform: "translate(4px)",
  fontSize: 36,
  lineHeight: 0,
};

/**
 * The box a logo is drawn in. Steam's own fits its pop-up (40px) and its
 * notification list (44px). Decky uses the 44px one in the 40px pop-up too,
 * so there the logo is 40px and centred, or it would stick out of the toast.
 */
const BOX_STYLE: CSSProperties = STANDALONE
  ? { position: "relative", width: "100%", height: "100%" }
  : {
      position: "relative",
      width: 40,
      height: 40,
      margin: "calc((100% - 40px) / 2)",
    };

/** Draw `picture` in a toast's logo box. */
export function inLogoBox(picture: ReactNode): ReactElement {
  return createElement("div", { style: BOX_STYLE }, picture);
}

/** Unifideck's mark, sized and placed like Steam's own logo. */
function unifideckLogo(): ReactElement {
  return inLogoBox(
    createElement("div", { style: MARK_STYLE }, createElement(UnifideckIcon)),
  );
}

interface AppOverview {
  appid: number;
  display_name?: string;
  BIsShortcut?: () => boolean;
}

interface AppStore {
  allApps?: Iterable<AppOverview>;
  GetAppOverviewByAppID?: (appid: number) => AppOverview | null;
  GetIconURLForApp?: (app: AppOverview) => string | null;
}

const appStore = (): AppStore | undefined =>
  (window as unknown as { appStore?: AppStore }).appStore;

/** The appid of the library's shortcut named `title`, or null. */
function findShortcut(title: string): number | null {
  for (const app of appStore()?.allApps ?? []) {
    if (app.display_name === title && app.BIsShortcut?.()) return app.appid;
  }
  return null;
}

/** How often, and how many times, to look for an icon still being loaded. */
const ICON_CHECK_MS = 100;
const ICON_CHECKS = 30;

/**
 * The game's icon, as Steam draws it in the library.
 *
 * `AppImage` must be created in here and never be part of the toast's data.
 * Steam keeps toasts in a MobX store, which wraps every function it finds in
 * them, and a class component that was wrapped throws when React renders it.
 *
 * Steam loads a shortcut's icon the first time it is drawn, then puts a new
 * overview in its store. So this keeps the appid, not the overview, and looks
 * again until the icon is there. A game without one keeps Unifideck's mark.
 */
const GameIcon: FC<{ appId: number }> = ({ appId }) => {
  const [checks, countCheck] = useReducer((n: number) => n + 1, 0);
  const app = appStore()?.GetAppOverviewByAppID?.(appId) ?? null;
  const loading = !!app && !appStore()?.GetIconURLForApp?.(app);
  useEffect(() => {
    if (!loading || checks >= ICON_CHECKS) return;
    const timer = setTimeout(countCheck, ICON_CHECK_MS);
    return () => clearTimeout(timer);
  }, [loading, checks]);
  const AppImage = getAppImage();
  if (!app || loading || !AppImage) return unifideckLogo();
  return inLogoBox(
    createElement(AppImage, { app, eAssetType: AppAssetType.Icon }),
  );
};

/** The logo: the game's icon, or Unifideck's mark when there is no game. */
export function toastLogo(gameTitle?: string): ReactNode {
  const appId = gameTitle ? findShortcut(gameTitle) : null;
  if (appId !== null && getAppImage()) {
    return createElement(GameIcon, { appId });
  }
  return unifideckLogo();
}

/** The small icon beside the title. */
export function toastIcon(severity?: ToastSeverity): ReactNode {
  switch (severity) {
    case "success":
      return createElement(FaCheckCircle, { color: UI.green });
    case "warning":
      return createElement(FaExclamationTriangle, { color: UI.amber });
    case "error":
      return createElement(FaExclamationTriangle, { color: UI.dangerText });
    default:
      return createElement(FaInfoCircle);
  }
}
