/**
 * Function patching: wrap a method and undo it later.
 *
 * Same contract as `@decky/ui`'s patcher, so patches from both layer
 * cleanly on the same slot (Decky and other plugins patch Steam too): each
 * wrapper keeps its predecessor in `__deckyOrig`/`__deckyPatch`, and
 * `unpatch()` removes exactly this layer even when others sit on top.
 *
 * Ours so the plugin's Steam patching does not depend on which `@decky/ui`
 * the running Decky Loader ships.
 */

export const callOriginal = Symbol("DECKY_CALL_ORIGINAL");

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type AnyFn = (this: any, ...args: any[]) => any;

export interface Patch {
  object: Record<PropertyKey, unknown>;
  property: PropertyKey;
  handler: AnyFn;
  patchedFunction: AnyFn;
  original: AnyFn;
  hasUnpatched: boolean;
  unpatch: () => void;
}

interface PatchedFn extends AnyFn {
  __deckyPatch?: Patch;
  __deckyOrig?: AnyFn;
}

export interface PatchOptions {
  /** Remove the patch after its first call. */
  singleShot?: boolean;
}

function install(
  object: object,
  property: PropertyKey,
  handler: AnyFn,
  makeWrapper: (patch: { current: Patch | null }) => AnyFn,
): Patch {
  const obj = object as Record<PropertyKey, unknown>;
  const original = obj[property] as AnyFn;
  const ref: { current: Patch | null } = { current: null };
  const wrapper = makeWrapper(ref) as PatchedFn;
  // Statics of the original (e.g. a component's displayName) stay visible.
  if (typeof original === "function") Object.assign(wrapper, original);
  wrapper.toString = () => String(original);
  const patch: Patch = {
    object: obj,
    property,
    handler,
    patchedFunction: wrapper,
    original,
    hasUnpatched: false,
    unpatch: () => unpatch(patch),
  };
  Object.defineProperty(wrapper, "__deckyOrig", {
    configurable: true,
    get: () => patch.original,
    set: (v: AnyFn) => {
      patch.original = v;
    },
  });
  wrapper.__deckyPatch = patch;
  obj[property] = wrapper;
  ref.current = patch;
  return patch;
}

/** Remove one layer, wherever it sits in a stack of patches. */
function unpatch(patch: Patch): void {
  if (patch.hasUnpatched) throw new Error("Function is already unpatched.");
  let owner: Record<PropertyKey, unknown> = patch.object;
  let prop: PropertyKey = patch.property;
  while (owner[prop] && owner[prop] !== patch.patchedFunction) {
    const next = (owner[prop] as PatchedFn).__deckyPatch;
    if (!next) break;
    owner = next as unknown as Record<PropertyKey, unknown>;
    prop = "original";
  }
  if (owner[prop] === patch.patchedFunction) {
    owner[prop] = patch.original;
  }
  patch.hasUnpatched = true;
}

/** Run `handler(args)` before the original. */
export function beforePatch(
  object: object,
  property: PropertyKey,
  handler: (this: unknown, args: unknown[]) => void,
  options: PatchOptions = {},
): Patch {
  return install(
    object,
    property,
    handler,
    (ref) =>
      function (this: unknown, ...args: unknown[]) {
        const patch = ref.current!;
        handler.call(this, args);
        const ret = patch.original.call(this, ...args);
        if (options.singleShot) patch.unpatch();
        return ret;
      },
  );
}

/** Run the original, then `handler(args, ret)`; its result is returned. */
export function afterPatch(
  object: object,
  property: PropertyKey,
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  handler: (this: any, args: any[], ret: any) => any,
  options: PatchOptions = {},
): Patch {
  return install(
    object,
    property,
    handler,
    (ref) =>
      function (this: unknown, ...args: unknown[]) {
        const patch = ref.current!;
        let ret = patch.original.call(this, ...args);
        ret = handler.call(this, args, ret);
        if (options.singleShot) patch.unpatch();
        return ret;
      },
  );
}

/** Run `handler(args)` instead; return `callOriginal` to defer. */
export function replacePatch(
  object: object,
  property: PropertyKey,
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  handler: (this: any, args: any[]) => any,
  options: PatchOptions = {},
): Patch {
  return install(
    object,
    property,
    handler,
    (ref) =>
      function (this: unknown, ...args: unknown[]) {
        const patch = ref.current!;
        const ret = handler.call(this, args);
        if (ret === callOriginal) return patch.original.call(this, ...args);
        if (options.singleShot) patch.unpatch();
        return ret;
      },
  );
}
