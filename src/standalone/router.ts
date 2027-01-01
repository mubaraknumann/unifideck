/**
 * Patches Steam's pages by route, without Decky's router hook.
 *
 * Steam's gamepad router builds fresh route lists on every render. We wrap
 * its output and give the routes we patch our own children. With Decky
 * running, its hook does the work: two hooks would edit the same lists.
 */
import { createElement, useEffect, useReducer } from "react";
import type { ReactElement } from "react";
import {
  afterPatch,
  findInReactTree,
  type Patch,
} from "../lib/steam-bridge/kit";
import { steamReactRoot } from "./react-root";

/* Steam's fibers and route elements have no published types. */
/* eslint-disable @typescript-eslint/no-explicit-any */
export type RoutePatch = (props: any) => any;

interface Router {
  kind: "own" | "decky";
  addPatch(path: string, patch: RoutePatch): RoutePatch;
  removePatch(path: string, patch: RoutePatch): void;
  dispose(): void;
}

const GAMEPAD_UI = 4;
const ORIGINAL = Symbol.for("unifideck.route.children");
const FIND_TRIES = 240;

function findRouterFiber(): any {
  const root = steamReactRoot();
  return (
    root &&
    findInReactTree(
      root,
      (n: any) =>
        n?.pendingProps?.loggedIn === undefined &&
        typeof n?.type === "function" &&
        String(n.type).includes("Settings.Root()"),
    )
  );
}

/** Render the nearest class ancestor empty once, so all below mounts fresh. */
function remount(fiber: any): void {
  let f = fiber?.return;
  while (f && typeof f.stateNode?.forceUpdate !== "function") f = f.return;
  if (!f) return;
  const instance = f.stateNode;
  const own = Object.prototype.hasOwnProperty.call(instance, "render");
  const render = instance.render;
  instance.render = () => {
    if (own) instance.render = render;
    else delete instance.render;
    setTimeout(() => instance.forceUpdate(), 0);
    return null;
  };
  instance.forceUpdate();
}

/** Every array of routes in the router's output. */
export function routeLists(node: any, out: any[][] = [], depth = 0): any[][] {
  if (!node || typeof node !== "object" || depth > 40) return out;
  if (Array.isArray(node)) {
    if (node.some((e) => typeof e?.props?.path === "string")) out.push(node);
    else node.forEach((child) => routeLists(child, out, depth + 1));
    return out;
  }
  return node.props ? routeLists(node.props.children, out, depth + 1) : out;
}

/** Run a route's patches on its original children, every time anew. */
export function patchRoute(
  route: any,
  patches: ReadonlySet<RoutePatch> | undefined,
): void {
  const props = route?.props;
  if (!props || (!patches?.size && !props[ORIGINAL])) return;
  const original = props[ORIGINAL] ?? props.children;
  if (!patches?.size) {
    props.children = original;
    delete props[ORIGINAL];
    return;
  }
  props[ORIGINAL] = original;
  const type = original?.type;
  // A copy with a function of our own, so that patching the page never
  // reaches Steam's element or component.
  const copy = original && {
    ...original,
    props: { ...original.props },
    ...(typeof type === "function"
      ? { type: (p: any) => createElement(type, p) }
      : {}),
  };
  let next: any = { ...props, children: copy };
  for (const patch of patches) {
    try {
      next = patch(next) ?? next;
    } catch (e) {
      console.error(`[Unifideck] patch of ${props.path} failed:`, e);
    }
  }
  props.children = next.children;
}

class OwnRouter implements Router {
  readonly kind = "own";
  private patches = new Map<string, Set<RoutePatch>>();
  private version = 0;
  private redraw = new Set<() => void>();
  private patch?: Patch;
  private installing = false;
  private disposed = false;
  private modeListener: { unregister?: () => void } | undefined;

  constructor() {
    const { SteamClient } = window as any;
    this.modeListener = SteamClient.UI.RegisterForUIModeChanged(
      (mode: number) => {
        if (mode !== GAMEPAD_UI || this.patch || this.installing) return;
        this.installing = true;
        this.install()
          .catch((e) =>
            console.error(
              "[Unifideck] library tabs and game pages are off:",
              e,
            ),
          )
          .finally(() => (this.installing = false));
      },
    );
  }

  private async install(): Promise<void> {
    let fiber = findRouterFiber();
    for (let i = 0; !fiber && i < FIND_TRIES && !this.disposed; i++) {
      await new Promise((done) => setTimeout(done, 500));
      fiber = findRouterFiber();
    }
    if (this.disposed) return;
    if (!fiber) throw new Error("Steam's router was not found");

    const apply = (tree: unknown) => this.apply(tree);
    const { redraw } = this;
    const version = () => this.version;
    function Patched({ tree }: { tree: ReactElement }) {
      apply(tree);
      return tree;
    }
    function Wrapper({ tree }: { tree: ReactElement }) {
      const [, bump] = useReducer((n: number) => n + 1, 0);
      useEffect(() => {
        redraw.add(bump);
        return () => void redraw.delete(bump);
      }, []);
      // Route patches may call hooks: a changed set needs a fresh mount.
      return createElement(Patched, { key: version(), tree });
    }
    this.patch = afterPatch(
      fiber.elementType,
      "type",
      (_args: unknown[], tree: any) =>
        this.disposed || !tree ? tree : createElement(Wrapper, { tree }),
    );
    fiber.type = fiber.elementType.type;
    if (fiber.alternate) fiber.alternate.type = fiber.type;
    remount(fiber);
  }

  private apply(tree: unknown): void {
    if (this.disposed) return;
    for (const list of routeLists(tree)) {
      for (const route of list) {
        patchRoute(route, this.patches.get(route?.props?.path));
      }
    }
  }

  private changed(): void {
    this.version++;
    this.redraw.forEach((bump) => bump());
  }

  addPatch(path: string, patch: RoutePatch): RoutePatch {
    const set = this.patches.get(path) ?? new Set();
    this.patches.set(path, set.add(patch));
    this.changed();
    return patch;
  }

  removePatch(path: string, patch: RoutePatch): void {
    if (this.patches.get(path)?.delete(patch)) this.changed();
  }

  dispose(): void {
    this.disposed = true;
    this.patches.clear();
    this.modeListener?.unregister?.();
    this.patch?.unpatch();
    this.changed();
  }
}

function deckyRouter(): Router | null {
  const hook = (window as any).DeckyPluginLoader?.routerHook;
  if (!hook) return null;
  return {
    kind: "decky",
    addPatch: (path, patch) => hook.addPatch(path, patch),
    removePatch: (path, patch) => hook.removePatch(path, patch),
    dispose: () => undefined,
  };
}

let current: Router | null = null;

export function router(): Router {
  current ??= deckyRouter() ?? new OwnRouter();
  return current;
}

export const routerKind = (): string => current?.kind ?? "none";

export function disposeRouter(): void {
  current?.dispose();
  current = null;
}
