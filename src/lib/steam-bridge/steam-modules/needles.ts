/**
 * Needle matching that survives minifier output style.
 *
 * A needle is a readable fragment of Steam's code: a `#Loc_Token`, a prop
 * or method name, an assertion message. Never a minified identifier.
 *
 * Quote characters in a needle match any quote: webpack builds emitted
 * `role:"gridcell"` where Vite builds emit ``role:`gridcell` ``, so a needle
 * written with `"` matches all three of `"`, `'` and `` ` ``.
 */

const QUOTES = /["'`]/;
const cache = new Map<string, RegExp>();

function escape(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function quoteNeutral(needle: string): RegExp {
  let re = cache.get(needle);
  if (!re) {
    re = new RegExp(needle.split(QUOTES).map(escape).join("[\"'`]"));
    cache.set(needle, re);
  }
  return re;
}

/** True when `source` contains `needle` (quote-neutral, see above). */
export function hasNeedle(source: string, needle: string): boolean {
  if (!QUOTES.test(needle)) return source.includes(needle);
  return quoteNeutral(needle).test(source);
}

/** True when `source` contains every needle. */
export function hasNeedles(
  source: string,
  needles: readonly string[],
): boolean {
  for (const n of needles) if (!hasNeedle(source, n)) return false;
  return true;
}

/**
 * True when `source` references the identifier `name` as a whole word
 * (not as part of a longer identifier, and not as a property `.name`).
 * Used to relate two values of the same chunk by the names the runtime
 * gave us, never by names written in our code.
 */
export function referencesName(source: string, name: string): boolean {
  if (!name) return false;
  const re = new RegExp(`(^|[^\\w$.])${escape(name)}(?![\\w$])`);
  return re.test(source);
}
