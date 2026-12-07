/**
 * Shapes of the values Steam's bundle holds, and the source text that
 * identifies each one.
 *
 * "Own source" is the text of the value itself, not of the file it came
 * from: a memo's inner `type`, a forwardRef's `render`, a class and its
 * prototype methods, or an instance's class. Webpack let us match a whole
 * module's factory source; Vite flattens thousands of modules into one
 * chunk, so on Vite a value is recognised by its own source alone.
 */

export const REACT_FORWARD_REF = Symbol.for("react.forward_ref");
export const REACT_MEMO = Symbol.for("react.memo");

/** A `React.forwardRef` object: its `render` is read on every render. */
export interface ForwardRefObject {
  $$typeof: symbol;
  render: (props: Record<string, unknown>, ref: unknown) => unknown;
}

/** A `React.memo` object over a function component. */
export interface MemoObject {
  $$typeof: symbol;
  type: (props: Record<string, unknown>, ref: unknown) => unknown;
}

export type AnyFn = (...args: unknown[]) => unknown;

export function isFn(v: unknown): v is AnyFn {
  return typeof v === "function";
}

export function isForwardRef(v: unknown): v is ForwardRefObject {
  const o = v as ForwardRefObject | null;
  return (
    !!o && o.$$typeof === REACT_FORWARD_REF && typeof o.render === "function"
  );
}

export function isMemo(v: unknown): v is MemoObject {
  const o = v as MemoObject | null;
  return !!o && o.$$typeof === REACT_MEMO && typeof o.type === "function";
}

/** A class component constructor. */
export function isClassComponent(
  v: unknown,
): v is { prototype: Record<string, unknown> } {
  return (
    typeof v === "function" &&
    !!(v as { prototype?: { isReactComponent?: unknown } }).prototype
      ?.isReactComponent
  );
}

/** `String(v)`, or "" when that throws (revoked proxies, host objects). */
export function src(v: unknown): string {
  try {
    return String(v);
  } catch {
    return "";
  }
}

/** Methods and accessors declared on `proto` itself, as source text. */
function prototypeSource(proto: object | null): string {
  if (!proto || proto === Object.prototype || proto === Function.prototype) {
    return "";
  }
  let out = "";
  let names: string[];
  try {
    names = Object.getOwnPropertyNames(proto);
  } catch {
    return "";
  }
  for (const name of names) {
    if (name === "constructor") continue;
    try {
      const d = Object.getOwnPropertyDescriptor(proto, name);
      if (typeof d?.value === "function") out += src(d.value);
      if (d?.get) out += src(d.get);
      if (d?.set) out += src(d.set);
    } catch {
      /* a hostile descriptor: skip it */
    }
  }
  return out;
}

/** True for a plain data object (`{}` literal or null prototype). */
function isPlainObject(v: object): boolean {
  const proto = Object.getPrototypeOf(v);
  return proto === null || proto === Object.prototype;
}

/**
 * The source text that identifies `v` (see the file comment). Empty for
 * values with no code of their own: strings, numbers, plain data objects.
 */
export function ownSource(v: unknown): string {
  try {
    if (isMemo(v)) {
      const inner = v.type as unknown;
      return src(inner) + (isForwardRef(inner) ? src(inner.render) : "");
    }
    if (isForwardRef(v)) return src(v.render);
    if (typeof v === "function") {
      const proto = (v as { prototype?: object }).prototype ?? null;
      return src(v) + prototypeSource(proto);
    }
    if (v && typeof v === "object" && !Array.isArray(v) && !isPlainObject(v)) {
      const proto = Object.getPrototypeOf(v) as object | null;
      const ctor = (proto as { constructor?: unknown } | null)?.constructor;
      return (
        (typeof ctor === "function" ? src(ctor) : "") + prototypeSource(proto)
      );
    }
  } catch {
    /* fall through */
  }
  return "";
}

/**
 * True when `v` is a CSS-module class map: a non-empty plain object whose
 * every own property is a string data property (no getters, so reading it
 * cannot run code).
 */
export function isClassMapObject(v: unknown): v is Record<string, string> {
  if (!v || typeof v !== "object" || Array.isArray(v)) return false;
  try {
    if (!isPlainObject(v)) return false;
    const keys = Object.keys(v);
    if (keys.length === 0) return false;
    for (const k of keys) {
      const d = Object.getOwnPropertyDescriptor(v, k);
      if (!d || d.get || typeof d.value !== "string") return false;
    }
    return true;
  } catch {
    return false;
  }
}
