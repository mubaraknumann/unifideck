/**
 * Toasts through Steam's own notification tables.
 *
 * Steam chooses a toast's component by its type. Types it does not know are
 * looked up in plain tables, so Unifideck adds its type there and draws with
 * Steam's own toast templates. Nothing of Steam's is replaced.
 *
 * Three tables need the type. The tray reads the third (`settings`) without a
 * check, and a type missing there throws inside Steam's render and takes the
 * whole gamepad UI down. So all of them must be found, or toasts stay off.
 */
import type { ComponentType, ReactNode } from "react";
import { ErrorBoundary } from "@decky/ui";
import { viteModules } from "../lib/steam-bridge/steam-modules";

const TOAST_TYPE = 21828;
const TOAST_NAME = "unifideck";
/** Steam's `location` for the small pop-up; anything else is the tray. */
const POPUP = 1;

export interface ToastInput {
  title: ReactNode;
  body?: ReactNode;
  icon?: ReactNode;
  logo?: ReactNode;
  duration?: number;
  onClick?: () => void;
}

interface Notification {
  data: ToastInput;
  rtCreated: number;
  bNewIndicator: boolean;
}

interface ToastProps {
  location: number;
  group: { notifications: Notification[] };
  onDismiss?: () => void;
}

type Part = ComponentType<Record<string, unknown>>;
type Scope = Record<string, unknown>;

export interface ToastTables {
  /** Steam's notification name to its type. */
  types: Map<unknown, number>;
  /** Notification name to the component that draws it. */
  components: Record<string, unknown>;
  /** Type to its settings. */
  settings: Record<number, unknown>;
}

const source = (value: unknown): string =>
  typeof value === "function" ? String(value) : "";

/** Find the three tables from the code of Steam's toast renderer. */
export function findToastTables(
  scope: Scope,
  renderer: unknown,
): ToastTables | null {
  const pick = source(renderer).match(/=([\w$]+)\([\w$]+\.group\.eType\)/)?.[1];
  const names =
    pick &&
    source(scope[pick]).match(
      /default:\{let ([\w$]+)=([\w$]+)\([\w$]+\);if\(\1\)\{.*?if\(([\w$]+)\[\1\]\)return \3\[\1\]/s,
    );
  if (!names) return null;
  const typesName = source(scope[names[2]]).match(
    /\[\.\.\.([\w$]+)\]\.find/,
  )?.[1];
  let settingsName: string | undefined;
  for (const value of Object.values(scope)) {
    settingsName = source(value).match(
      /=([\w$]+)\[[\w$]+\.eType\];return![\w$]+\.BIsFeatureBlocked/,
    )?.[1];
    if (settingsName) break;
  }
  const types = typesName ? scope[typesName] : null;
  const components = scope[names[3]] as Record<string, unknown> | undefined;
  const settings = settingsName
    ? (scope[settingsName] as Record<number, { eFeature?: unknown }>)
    : null;
  if (!(types instanceof Map) || !components || !settings) return null;
  // The download toast exists in every build: proof this is the right table.
  if (typeof settings[1]?.eFeature !== "number") return null;
  return { types: types as Map<unknown, number>, components, settings };
}

function findParts() {
  const rendered = (props: string[]) =>
    (viteModules.renderedWith(props)[0]?.value ?? null) as Part | null;
  return {
    Popup: rendered([
      "logo",
      "icon",
      "title",
      "body",
      "onActivate",
      "onDismiss",
    ]),
    Row: rendered(["location", "logo", "onActivate", "bNewIndicator"]),
    RowHeader: rendered(["icon", "title", "location", "timestamp"]),
    RowBody: rendered(["multiline"]),
  };
}

function toastComponent(parts: ReturnType<typeof findParts>) {
  const { Popup, Row, RowHeader, RowBody } = parts;
  if (!Popup) return null;
  const UnifideckToast = ({ location, group, onDismiss }: ToastProps) => {
    const { data, rtCreated, bNewIndicator } = group.notifications[0];
    const { logo, icon, title, body } = data;
    if (location === POPUP || !Row || !RowHeader || !RowBody) {
      return (
        <Popup
          logo={logo}
          icon={icon}
          title={title}
          body={body}
          onActivate={data.onClick}
          onDismiss={onDismiss}
        />
      );
    }
    return (
      <Row
        location={location}
        logo={logo}
        onActivate={data.onClick ?? (() => undefined)}
        bNewIndicator={bNewIndicator}
      >
        <RowHeader
          icon={icon}
          title={title}
          location={location}
          timestamp={rtCreated}
        />
        <RowBody multiline>{body}</RowBody>
      </Row>
    );
  };
  // Steam draws every toast in one window: an error in ours would close it
  // for all of them until Steam restarts.
  const SafeToast = (props: ToastProps) => (
    <ErrorBoundary>
      <UnifideckToast {...props} />
    </ErrorBoundary>
  );
  return SafeToast;
}

let mounted = false;

/** Add Unifideck's toast type to Steam. Throws when a table is missing. */
export function mountToasts(): () => void {
  const renderer = viteModules.findBySource([
    "controller:`notification`",
    "method:",
  ])[0];
  const scope = renderer && viteModules.scopeOf(renderer.unit);
  const tables = scope && findToastTables(scope, renderer.value);
  const component = toastComponent(findParts());
  if (!tables || !component) {
    throw new Error(
      `Steam's toast ${tables ? "template" : "tables"} not found`,
    );
  }
  tables.settings[TOAST_TYPE] = { eFeature: 0, showToast: true };
  tables.types.set(TOAST_NAME, TOAST_TYPE);
  tables.components[TOAST_NAME] = component;
  mounted = true;
  return () => {
    mounted = false;
    // `settings` stays: a toast may still be in the tray, which reads it.
    tables.types.delete(TOAST_NAME);
    delete tables.components[TOAST_NAME];
  };
}

interface NotificationStore {
  m_nNextTestNotificationID: number;
  ProcessNotification: (
    info: unknown,
    notification: unknown,
    action: number,
  ) => void;
}

export function sendToast(input: ToastInput): void {
  if (!mounted) throw new Error("toasts are off");
  const store = (window as unknown as { NotificationStore: NotificationStore })
    .NotificationStore;
  const duration = input.duration ?? 5000;
  store.ProcessNotification(
    {
      showToast: true,
      sound: 6,
      playSound: true,
      eFeature: 0,
      toastDurationMS: duration,
      bCritical: false,
      fnTray: (notification: unknown, tray: unknown[]) =>
        tray.unshift({ eType: TOAST_TYPE, notifications: [notification] }),
    },
    {
      // The name Steam uses: it finds the toast to expire by this id.
      notificationID: store.m_nNextTestNotificationID++,
      bNewIndicator: true,
      rtCreated: Math.floor(Date.now() / 1000),
      eType: TOAST_TYPE,
      eSource: 1,
      nToastDurationMS: duration,
      data: input,
    },
    0,
  );
}
