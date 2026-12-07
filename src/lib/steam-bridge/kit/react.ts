/**
 * React element/fiber helpers for patching Steam's UI.
 *
 * Same behaviour as `@decky/ui`'s equivalents (see each), kept here so the
 * plugin's Steam patching does not depend on the running Decky's library.
 */
import { afterPatch } from "./patcher";

type AnyObject = Record<PropertyKey, unknown>;

export interface FindInTreeOptions {
  /** Only descend through these keys (default: every key). */
  walkable?: string[] | null;
  /** Never descend through these keys. */
  ignore?: string[];
}

/** A tree filter; nodes are whatever the tree holds (elements, fibers). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type TreeFilter = (node: any) => boolean;

/** Depth-first: the first object in `parent` (inclusive) `filter` accepts. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function findInTree<T = any>(
  parent: unknown,
  filter: TreeFilter,
  opts: FindInTreeOptions = {},
): T | null {
  const { walkable = null, ignore = [] } = opts;
  if (!parent || typeof parent !== "object") return null;
  if (filter(parent)) return parent as T;
  if (Array.isArray(parent)) {
    for (const x of parent) {
      const hit = findInTree<T>(x, filter, opts);
      if (hit) return hit;
    }
    return null;
  }
  for (const key of walkable ?? Object.keys(parent)) {
    if (ignore.includes(key)) continue;
    const hit = findInTree<T>((parent as AnyObject)[key], filter, opts);
    if (hit) return hit;
  }
  return null;
}

/** `findInTree` over React elements and fibers. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function findInReactTree<T = any>(
  node: unknown,
  filter: TreeFilter,
): T | null {
  return findInTree<T>(node, filter, {
    walkable: ["props", "children", "child", "sibling"],
  });
}

/**
 * Replace `node[prop]` (a memo/forwardRef object) with a shallow copy we
 * own, once, so patching its `type`/`render` changes this element only and
 * never Steam's shared component.
 */
export function wrapReactType<T extends AnyObject>(
  node: T,
  prop: keyof T & string = "type" as keyof T & string,
): AnyObject {
  const current = node[prop] as AnyObject | undefined;
  if (current?.__DECKY_WRAPPED) return current;
  const copy = { ...(current ?? {}), __DECKY_WRAPPED: true };
  (node as AnyObject)[prop] = copy;
  return copy;
}

/** Like `wrapReactType`, for a class component: a subclass we own. */
export function wrapReactClass<T extends AnyObject>(
  node: T,
  prop: keyof T & string = "type" as keyof T & string,
): unknown {
  const current = node[prop] as AnyObject | undefined;
  if (current?.__DECKY_WRAPPED) return current;
  const cls = node[prop] as unknown as new (...a: unknown[]) => object;
  const wrapped = class extends cls {};
  (wrapped as unknown as AnyObject).__DECKY_WRAPPED = true;
  (node as AnyObject)[prop] = wrapped;
  return wrapped;
}

// ── hook stubs ────────────────────────────────────────────

type Hooks = Record<string, unknown>;

/** React's live hook dispatcher (React 18 and 19 layouts). */
export function reactHookDispatcher(): Hooks | null {
  const react = (window as unknown as { SP_REACT?: AnyObject }).SP_REACT;
  if (!react) return null;
  const legacy = (
    react.__SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED as
      | { ReactCurrentDispatcher?: { current?: Hooks } }
      | undefined
  )?.ReactCurrentDispatcher?.current;
  if (legacy) return legacy;
  const client =
    react.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE as
      | AnyObject
      | undefined;
  if (!client) return null;
  return (
    (Object.values(client).find(
      (p) => !!p && typeof (p as Hooks).useEffect === "function",
    ) as Hooks | undefined) ?? null
  );
}

const STUBBED = [
  "useContext",
  "useCallback",
  "useLayoutEffect",
  "useEffect",
  "useMemo",
  "useRef",
  "useState",
] as const;

/**
 * Call a function component outside React, with its hooks answered by
 * inert stubs, to read the element tree it returns (for example, to reach
 * the class a wrapper renders). Hooks are restored even if it throws.
 */
export function fakeRenderComponent<T = { type?: unknown }>(
  fn: (hooks: Hooks) => unknown,
  customHooks: Hooks = {},
): T {
  const hooks = reactHookDispatcher();
  if (!hooks) return fn({}) as T;
  const saved: Hooks = {};
  for (const name of STUBBED) saved[name] = hooks[name];
  hooks.useCallback = (cb: unknown) => cb;
  hooks.useContext = (ctx: { _currentValue?: unknown } | undefined) =>
    ctx?._currentValue;
  hooks.useLayoutEffect = () => undefined;
  hooks.useMemo = (cb: unknown) => cb;
  hooks.useEffect = () => undefined;
  hooks.useRef = (val: unknown) => ({ current: val || {} });
  hooks.useState = (v: unknown) => {
    let val = v;
    return [
      val,
      (n: unknown) => {
        val = n;
      },
    ];
  };
  Object.assign(hooks, customHooks);
  try {
    return fn(hooks) as T;
  } finally {
    for (const name of Object.keys(customHooks)) {
      if (!(name in saved)) delete hooks[name];
    }
    Object.assign(hooks, saved);
  }
}

// ── tree patcher ──────────────────────────────────────────

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Step = (tree: any) => any;
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Handler = (args: any[], ret: any) => any;

function patchComponent(
  node: AnyObject,
  handler: Handler,
  steps: Step[],
  step: number,
  caches: Array<Map<unknown, unknown>>,
  prop = "type",
): void {
  const next = steps[step + 1]
    ? stepHandler(handler, steps, step + 1, caches)
    : handler;
  const value = node[prop] as AnyObject | ((...a: unknown[]) => unknown);
  if (typeof value === "function") {
    afterPatch(node, prop, next);
    return;
  }
  if (value && typeof value === "object") {
    const proto = (value as { prototype?: { render?: unknown } }).prototype;
    if (proto?.render) {
      wrapReactClass(node);
      afterPatch(
        (node[prop] as { prototype: object }).prototype,
        "render",
        next,
      );
      return;
    }
    const wrapped = wrapReactType(node, prop);
    patchComponent(
      wrapped,
      handler,
      steps,
      step,
      caches,
      wrapped.render ? "render" : "type",
    );
  }
}

function handleStep(
  tree: unknown,
  handler: Handler,
  steps: Step[],
  step: number,
  caches: Array<Map<unknown, unknown>>,
): unknown {
  const cache = caches[step] ?? (caches[step] = new Map());
  const node = steps[step](tree) as AnyObject | null | undefined;
  if (!node || !node.type) return tree;
  const cached = cache.get(node.type);
  if (cached) {
    node.type = cached;
    return tree;
  }
  const originalType = node.type;
  patchComponent(node, handler, steps, step, caches);
  cache.set(originalType, node.type);
  return tree;
}

function stepHandler(
  handler: Handler,
  steps: Step[],
  step: number,
  caches: Array<Map<unknown, unknown>>,
): Handler {
  return (_args, tree) => handleStep(tree, handler, steps, step, caches);
}

/**
 * Patch a nested render chain: each step finds the next element in the
 * previous render's output; its component is patched (cached per original
 * type) and `handler` runs on the last one's output.
 */
export function createReactTreePatcher(
  steps: Step[],
  handler: Handler,
): Handler {
  return stepHandler(handler, steps, 0, []);
}
