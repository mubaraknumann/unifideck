/**
 * Read JSX call sites out of minified source.
 *
 * A component wrapped by MobX's `observer` (a `React.memo` whose `type`
 * only calls a closure) has no recognisable source of its own. Its
 * callers do: `(0,Y.jsx)(B6,{tabs:i,activeTab:r,onShowTab:n})`. These
 * helpers list the components a source renders and the top-level prop
 * names it passes, so such a component is found by how Steam uses it.
 */

/** One `jsx(Component, {props})` call: the component's identifier and the
 *  top-level keys of its props object. */
export interface JsxCall {
  component: string;
  props: string[];
}

const CALL = /\.jsxs?\)\(([\w$]+),\{/g;
const MAX_SCAN = 8000;

function skipString(s: string, i: number, end: number): number {
  const quote = s[i];
  let j = i + 1;
  while (j < end && s[j] !== quote) {
    if (s[j] === "\\") {
      j += 2;
      continue;
    }
    if (quote === "`" && s[j] === "$" && s[j + 1] === "{") {
      let depth = 1;
      j += 2;
      while (j < end && depth > 0) {
        if (s[j] === "{") depth++;
        else if (s[j] === "}") depth--;
        j++;
      }
      continue;
    }
    j++;
  }
  return j + 1;
}

/**
 * The top-level keys of the object literal whose `{` is at `s[open]`.
 * Spreads (`...e`) are skipped; shorthand keys (`{tabs}`) are included.
 */
export function objectKeysAt(s: string, open: number): string[] {
  const keys: string[] = [];
  const end = Math.min(s.length, open + MAX_SCAN);
  let depth = 0;
  let token = "";
  let inKey = true;
  let i = open;
  const flush = () => {
    if (inKey && token && !token.startsWith("...")) keys.push(token);
    token = "";
  };
  while (i < end) {
    const ch = s[i];
    if (ch === '"' || ch === "'" || ch === "`") {
      if (depth === 1 && inKey) {
        // A quoted key such as "aria-labelledby": keep its text.
        const stop = skipString(s, i, end);
        token = s.slice(i + 1, stop - 1);
        i = stop;
        continue;
      }
      i = skipString(s, i, end);
      continue;
    }
    if (ch === "{" || ch === "(" || ch === "[") {
      depth++;
      if (depth === 1) {
        inKey = true;
        token = "";
      }
      i++;
      continue;
    }
    if (ch === "}" || ch === ")" || ch === "]") {
      if (depth === 1) flush();
      depth--;
      i++;
      if (depth === 0) break;
      continue;
    }
    if (depth === 1) {
      if (ch === ",") {
        flush();
        inKey = true;
      } else if (ch === ":" && inKey) {
        flush();
        inKey = false;
      } else if (inKey && /[\w$.]/.test(ch)) {
        token += ch;
      }
    }
    i++;
  }
  return keys;
}

/** Every `jsx(Component, {…})` call in `source`. */
export function jsxCalls(source: string): JsxCall[] {
  const out: JsxCall[] = [];
  for (const m of source.matchAll(CALL)) {
    const open = (m.index ?? 0) + m[0].length - 1;
    out.push({ component: m[1], props: objectKeysAt(source, open) });
  }
  return out;
}

/** The components `source` renders with every prop in `props`. */
export function componentsRenderedWith(
  source: string,
  props: readonly string[],
): string[] {
  return jsxCalls(source)
    .filter((c) => props.every((p) => c.props.includes(p)))
    .map((c) => c.component);
}
