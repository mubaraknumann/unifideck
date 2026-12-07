/**
 * Webpack builds of Steam's UI (stable clients up to late 2026).
 *
 * Steam's webpack `require` is borrowed by pushing a throwaway chunk onto
 * `window.webpackChunksteamui`. A module is matched by its factory source
 * (immune to runtime patching of its exports), then its exports are read.
 */

export interface WebpackRequire {
  (id: string): unknown;
  m: Record<string, unknown>;
}

let cachedRequire: WebpackRequire | null = null;

/** Steam's webpack `require`, or null on a non-webpack build. */
export function getWebpackRequire(): WebpackRequire | null {
  if (cachedRequire) return cachedRequire;
  const w = window as unknown as { webpackChunksteamui?: unknown[] };
  if (!Array.isArray(w.webpackChunksteamui)) return null;
  let req: WebpackRequire | undefined;
  try {
    w.webpackChunksteamui.push([
      [`unifideck_modules_${Math.random()}`],
      {},
      (r: WebpackRequire) => {
        req = r;
      },
    ] as never);
  } catch {
    return null;
  }
  cachedRequire = req && req.m ? req : null;
  return cachedRequire;
}

/** Test hook: forget the borrowed `require`. */
export function resetWebpackRequire(): void {
  cachedRequire = null;
}

export function factorySource(req: WebpackRequire, id: string): string {
  try {
    return String(req.m[id]);
  } catch {
    return "";
  }
}

export function exportsOf(
  req: WebpackRequire,
  id: string,
): Record<string, unknown> {
  try {
    const e = req(id);
    return e && typeof e === "object" ? (e as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

/** The values of `exports`, skipping getters that throw. */
export function valuesOf(exports: Record<string, unknown>): unknown[] {
  const out: unknown[] = [];
  let keys: string[];
  try {
    keys = Object.keys(exports);
  } catch {
    return out;
  }
  for (const key of keys) {
    try {
      out.push(exports[key]);
    } catch {
      /* a throwing getter: skip it */
    }
  }
  return out;
}
