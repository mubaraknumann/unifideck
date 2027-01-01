/**
 * Vite builds of Steam's UI (beta clients from late 2026).
 *
 * Steam ships ES modules (`library.js` + `chunk~<hash>.js`); nearly all of
 * the UI is flattened into one chunk, and most components are not exported.
 * Decky Loader v4 resolves each chunk's top-level variables through its
 * backend debugger and publishes them on `window.DFLModules.moduleScopes`
 * (chunk file → scope object). A scope object is a snapshot of the
 * bindings: object identity is shared with Steam, so patching a memo's
 * `type` or a class prototype reaches Steam; a rebound `let` goes stale.
 *
 * Every value in those scopes is a candidate. A candidate is matched by its
 * own source (see `shapes.ts`), by how Steam's code renders it (JSX call
 * sites), or by its name inside the chunk that holds it. The names come
 * from the runtime, never from our code.
 */
import { componentsRenderedWith } from "./jsx-calls";
import { hasNeedles, referencesName } from "./needles";
import { isFn, ownSource } from "./shapes";

/** One top-level variable of one Steam chunk. */
export interface Candidate {
  value: unknown;
  /** The variable's name inside its chunk (minified; runtime-provided). */
  name: string;
  /** The chunk file, without its `?contenthash=` query. */
  unit: string;
}

interface DflModules {
  moduleScopes?: Map<string, Record<string, unknown> | undefined>;
  modules?: Map<string, Record<string, unknown> | undefined>;
}

interface DeckyResolverInternals {
  scopes: Map<number, { object?: Record<string, unknown> } | undefined>;
  scopedObjects: Map<number, unknown>;
}

/** What the Unifideck app publishes in place of Decky's `DFLModules`. */
interface StandaloneModules extends DflModules {
  resolveScope: (fn: unknown) => Promise<{ object?: unknown } | undefined>;
}

function standaloneModules(): StandaloneModules | undefined {
  return (window as unknown as { __unifideckModules?: StandaloneModules })
    .__unifideckModules;
}

function dflModules(): DflModules | null {
  const m =
    standaloneModules() ??
    (window as unknown as { DFLModules?: DflModules }).DFLModules;
  return m && m.moduleScopes instanceof Map ? m : null;
}

/** True when this Steam build is served as Vite chunks with Decky scopes. */
export function hasViteScopes(): boolean {
  const m = dflModules();
  return !!m && (m.moduleScopes?.size ?? 0) > 0;
}

function unitName(file: string): string {
  return file.split("?")[0];
}

// ── candidate index ───────────────────────────────────────

interface Index {
  stamp: string;
  candidates: Candidate[];
  scopes: Map<string, Record<string, unknown>>;
  sources: WeakMap<object, string>;
}

let index: Index | null = null;
const extraScopes = new Map<string, Record<string, unknown>>();

function stampOf(m: DflModules): string {
  return `${m.moduleScopes?.size ?? 0}/${extraScopes.size}`;
}

function buildIndex(m: DflModules): Index {
  const scopes = new Map<string, Record<string, unknown>>();
  for (const [file, scope] of m.moduleScopes ?? []) {
    if (scope && typeof scope === "object") scopes.set(unitName(file), scope);
  }
  for (const [unit, scope] of extraScopes) {
    if (!scopes.has(unit)) scopes.set(unit, scope);
  }
  const candidates: Candidate[] = [];
  const seen = new Set<unknown>();
  for (const [unit, scope] of scopes) {
    let names: string[];
    try {
      names = Object.keys(scope);
    } catch {
      continue;
    }
    for (const name of names) {
      let value: unknown;
      try {
        value = scope[name];
      } catch {
        continue;
      }
      if (!value || (typeof value !== "object" && typeof value !== "function"))
        continue;
      if (seen.has(value)) continue;
      seen.add(value);
      candidates.push({ value, name, unit });
    }
  }
  return { stamp: stampOf(m), candidates, scopes, sources: new WeakMap() };
}

function getIndex(): Index | null {
  const m = dflModules();
  if (!m) return null;
  if (!index || index.stamp !== stampOf(m)) index = buildIndex(m);
  return index;
}

/** Test hook: drop the index and any scopes resolved on demand. */
export function resetViteIndex(): void {
  index = null;
  extraScopes.clear();
}

function sourceOf(ix: Index, value: unknown): string {
  if (!value || (typeof value !== "object" && typeof value !== "function")) {
    return "";
  }
  const key = value as object;
  let s = ix.sources.get(key);
  if (s === undefined) {
    s = ownSource(value);
    ix.sources.set(key, s);
  }
  return s;
}

// ── queries ───────────────────────────────────────────────

/** Every candidate, in chunk order. */
export function candidates(): readonly Candidate[] {
  return getIndex()?.candidates ?? [];
}

/** The own source of `value`, cached for the life of the index. */
export function candidateSource(value: unknown): string {
  const ix = getIndex();
  return ix ? sourceOf(ix, value) : ownSource(value);
}

/** Candidates whose own source holds every needle and that `pick` accepts. */
export function findBySource(
  needles: readonly string[],
  pick?: (value: unknown, source: string) => boolean,
): Candidate[] {
  const ix = getIndex();
  if (!ix) return [];
  const out: Candidate[] = [];
  for (const c of ix.candidates) {
    const s = sourceOf(ix, c.value);
    if (!s || !hasNeedles(s, needles)) continue;
    if (pick && !pick(c.value, s)) continue;
    out.push(c);
  }
  return out;
}

/** The value named `name` in the scope of chunk `unit`, or undefined. */
export function lookupName(unit: string, name: string): unknown {
  const scope = getIndex()?.scopes.get(unit);
  if (!scope) return undefined;
  try {
    return scope[name];
  } catch {
    return undefined;
  }
}

/** All top-level variables of chunk `unit`, or undefined. */
export function scopeOf(unit: string): Record<string, unknown> | undefined {
  return getIndex()?.scopes.get(unit);
}

/** Candidates of chunk `unit` whose own source references `name`. */
export function referencing(
  unit: string,
  name: string,
  pick?: (value: unknown) => boolean,
): Candidate[] {
  const ix = getIndex();
  if (!ix) return [];
  const self = lookupName(unit, name);
  return ix.candidates.filter(
    (c) =>
      c.unit === unit &&
      c.name !== name &&
      c.value !== self &&
      (!pick || pick(c.value)) &&
      referencesName(sourceOf(ix, c.value), name),
  );
}

/** A value found by how Steam renders it, with how many call sites did. */
export interface RenderedComponent {
  value: unknown;
  calls: number;
}

/**
 * Components that Steam's code renders as `jsx(X, {…props})` with every
 * prop in `props`, resolved by name in the caller's own chunk. Optionally
 * limited to callers whose own source holds `callerNeedles`. Sorted by
 * number of call sites, most first.
 */
export function renderedWith(
  props: readonly string[],
  opts: {
    pick?: (value: unknown) => boolean;
    callerNeedles?: readonly string[];
  } = {},
): RenderedComponent[] {
  const ix = getIndex();
  if (!ix) return [];
  const counts = new Map<unknown, number>();
  for (const c of ix.candidates) {
    if (!isFn(c.value)) continue;
    const s = sourceOf(ix, c.value);
    if (!s.includes("jsx")) continue;
    if (opts.callerNeedles && !hasNeedles(s, opts.callerNeedles)) continue;
    for (const name of componentsRenderedWith(s, props)) {
      const value = lookupName(c.unit, name);
      if (value == null) continue;
      if (opts.pick && !opts.pick(value)) continue;
      counts.set(value, (counts.get(value) ?? 0) + 1);
    }
  }
  return [...counts.entries()]
    .map(([value, calls]) => ({ value, calls }))
    .sort((a, b) => b.calls - a.calls);
}

/** The single value in `list`, or null when there are none or several. */
export function only<T>(list: readonly T[]): T | null {
  return list.length === 1 ? list[0] : null;
}

/** The chunk that holds `value`, or null. */
export function unitOf(value: unknown): string | null {
  return candidates().find((c) => c.value === value)?.unit ?? null;
}

// ── on-demand scope resolution ────────────────────────────

let nextScopeId = 2_000_000_000;

/**
 * Resolve the scope of the chunk that defines `fn` through Decky's
 * backend (its debugger reads the function's `[[Scopes]]`) and add it to
 * the candidate index as `unit`. Reaches chunks Decky did not process at
 * boot (lazily loaded ones). Resolves false when Decky cannot do it.
 */
export async function addScopeOf(fn: unknown, unit: string): Promise<boolean> {
  if (!isFn(fn) || extraScopes.has(unit)) return extraScopes.has(unit);
  const standalone = standaloneModules();
  if (standalone) {
    const own = (await standalone.resolveScope(fn).catch(() => undefined))
      ?.object;
    if (!own || typeof own !== "object") return false;
    extraScopes.set(unit, own as Record<string, unknown>);
    index = null;
    return true;
  }
  const w = window as unknown as {
    _deckyModuleResolverInternals?: DeckyResolverInternals;
    DeckyBackend?: { call?: (route: string, ...args: unknown[]) => unknown };
  };
  const internals = w._deckyModuleResolverInternals;
  const call = w.DeckyBackend?.call;
  if (!internals || typeof call !== "function") return false;
  const id = nextScopeId++;
  try {
    internals.scopedObjects.set(id, fn);
    await call.call(w.DeckyBackend, "instrumentation/resolve_scope", id);
    const scope = internals.scopes.get(id)?.object;
    if (!scope || typeof scope !== "object") return false;
    extraScopes.set(unit, scope);
    index = null;
    return true;
  } catch {
    return false;
  } finally {
    internals.scopes.delete(id);
    internals.scopedObjects.delete(id);
  }
}
