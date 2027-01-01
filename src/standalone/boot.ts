/**
 * First script of the Unifideck app, run by the host inside Steam's UI.
 *
 * Must not import React or the UI library's index: both read the `SP_*`
 * globals while loading, and Steam itself does not set those. So this finds
 * React in Steam's modules, publishes it, and only then loads the rest.
 */
import * as steamModules from "decky-ui-v5/dist/module-system";
import { pluginUiState } from "../platform/plugin-ui";
import { setHostConfig, type HostConfig } from "./host";
import { resolveScope } from "./scopes";

interface SteamReact {
  version?: string;
  Fragment?: unknown;
  createElement?: unknown;
}

interface StandaloneHandle {
  build: string;
  dismount: () => void;
}

interface SteamWindow {
  App?: {
    BFinishedInitBeforeLogin?: () => boolean;
    BFinishedInitStageOne?: () => boolean;
  };
  SP_REACT?: SteamReact;
  SP_REACTDOM?: unknown;
  SP_JSX?: { jsx?: unknown; jsxs?: unknown; Fragment?: unknown };
  __unifideckModules?: unknown;
  __unifideckStandalone?: StandaloneHandle;
  webpackChunksteamui?: unknown;
}

const steam = window as unknown as SteamWindow;
const STEAM_START_LIMIT_MS = 120_000;
const DECKY_START_LIMIT_MS = 20_000;
const PLUGIN_ASIDE_LIMIT_MS = 15_000;

const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms));

/**
 * After a Steam restart Decky starts in the same second. Wait for it, so the
 * choice between its router hook and ours is made once, on what is there.
 */
async function deckyStarted(): Promise<void> {
  const deadline = performance.now() + DECKY_START_LIMIT_MS;
  while (!("DeckyPluginLoader" in window) && performance.now() < deadline) {
    await sleep(100);
  }
}

/**
 * Decky swaps the plugin's UI a moment after its backend has stepped aside.
 * Starting before that would patch Steam on top of the plugin's patches. A
 * plugin that is switched off in Decky never answers, hence the limit.
 */
async function pluginAside(): Promise<void> {
  const deadline = performance.now() + PLUGIN_ASIDE_LIMIT_MS;
  while (pluginUiState() !== "aside") {
    if (performance.now() > deadline) {
      console.warn(
        "[Unifideck] the Unifideck Decky plugin did not say it stepped aside: starting anyway",
      );
      return;
    }
    await sleep(100);
  }
}

async function steamStarted(): Promise<void> {
  const deadline = performance.now() + STEAM_START_LIMIT_MS;
  const ready = () =>
    steam.App?.BFinishedInitBeforeLogin?.() ??
    steam.App?.BFinishedInitStageOne?.() ??
    false;
  while (!ready()) {
    if (performance.now() > deadline) throw new Error("Steam did not start");
    await sleep(50);
  }
}

type Module = Record<string, unknown> | undefined;
const find = (has: (m: NonNullable<Module>) => boolean) =>
  steamModules.findModule((m: Module) => !!m && has(m)) as Module;

/** Publish Steam's React, unless Decky already has. */
function publishReact(): "found" | "already there" {
  if (steam.SP_REACT && steam.SP_JSX) return "already there";
  const react = find(
    (m) => !!(m.Component && m.PureComponent && m.useLayoutEffect),
  );
  const dom =
    find((m) => !!(m.createPortal && m.createRoot)) ??
    find(
      (m) =>
        !!(
          m.createPortal &&
          m.__DOM_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE
        ),
    );
  const jsx = find((m) => !!m.jsx && (!!m.jsxs || Object.keys(m).length === 1));
  if (!react || !dom || !jsx) {
    throw new Error(
      `React not found in Steam (react ${!!react}, dom ${!!dom}, jsx ${!!jsx})`,
    );
  }
  steam.SP_REACT = react;
  steam.SP_REACTDOM = dom;
  steam.SP_JSX = jsx.jsxs
    ? jsx
    : { jsx: jsx.jsx, jsxs: jsx.jsx, Fragment: react.Fragment };
  return "found";
}

/** True while another tool has Steam's React replaced with render stubs. */
function reactIsStubbed(): boolean {
  return [steam.SP_JSX?.jsx, steam.SP_REACT?.createElement].some((f) =>
    /hook called/.test(String(f)),
  );
}

export async function start(config: HostConfig): Promise<unknown> {
  setHostConfig(config);
  const running = steam.__unifideckStandalone;
  if (running?.build === config.build) return { status: "reconnected" };
  running?.dismount();

  await steamStarted();
  if (config.decky) await deckyStarted();
  if (config.decky && config.plugin) await pluginAside();
  if (steam.webpackChunksteamui) {
    throw new Error(
      "this Steam version is not supported by the Unifideck app yet: it needs " +
        "the Steam beta with the new UI build",
    );
  }
  const began = performance.now();
  await steamModules.initModules(resolveScope);
  const react = publishReact();
  if (reactIsStubbed()) throw new Error("Steam's React is in use by a stub");
  steam.__unifideckModules = { ...steamModules, resolveScope };

  const { mount } = await import("./app");
  const parts = mount(config.build);
  return {
    status: "started",
    ms: Math.round(performance.now() - began),
    scopes: steamModules.moduleScopes.size,
    react,
    ...parts,
  };
}
