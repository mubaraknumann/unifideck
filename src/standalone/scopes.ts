/**
 * The top-level variables of Steam's own modules.
 *
 * Most of Steam's components are not exported, and only a debugger can read a
 * function's scope. So the page parks a function here, the host reads its
 * scope through DevTools (`cdp.share_module_scope`) and leaves the live object
 * in `got`.
 */
import { post } from "./host";

interface Exchange {
  held: Map<number, unknown>;
  got: Map<number, unknown>;
}

const exchange: Exchange = { held: new Map(), got: new Map() };
(window as unknown as { __unifideckScopes: Exchange }).__unifideckScopes =
  exchange;

let lastKey = 0;

export async function resolveScope(
  fn: unknown,
): Promise<{ object: unknown } | undefined> {
  const key = ++lastKey;
  exchange.held.set(key, fn);
  try {
    const found = await post<boolean>("/scope", { id: key });
    return found ? { object: exchange.got.get(key) } : undefined;
  } finally {
    exchange.held.delete(key);
    exchange.got.delete(key);
  }
}
