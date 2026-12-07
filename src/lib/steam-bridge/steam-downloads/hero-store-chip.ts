/**
 * A small store chip on Steam's Downloads hero while one of our downloads
 * is at the top: the store's logo and name in the art's bottom-left
 * corner, so two downloads of one game from two stores can be told apart
 * at a glance.
 *
 * CSS only, nothing patched. Steam's hero art is the shortcut's custom
 * hero image (`/customimages/<appid>_hero.jpg`), so a rule keyed on that
 * src finds the art's container with `:has()` and draws the chip as its
 * `::after`. The rule exists only while Big Picture is on the Downloads
 * page: the game page header shows the same image and must stay clean.
 * (The hero component itself is a MobX class that is neither exported nor
 * safely patchable; read off the live client 2026-12-05.)
 *
 * A shortcut with no hero image shows its header art instead and gets no
 * chip; the row badge still names the store.
 */
import type { ReactElement } from "react";
import { storeGlyph } from "../../../components/shared/StoreIcon";
import { STORE_VISUALS } from "../../../types/store";
import type { StoreId } from "../../../types/api";
import { UI, TEXT_MIN } from "../../ui-colors";
import { gamepadMainWindow } from "../kit";

const STYLE_ID = "unifideck-downloads-hero-chip";
const DOWNLOADS_ROUTE = "/library/downloads";

type El = ReactElement<Record<string, unknown>> | null | undefined;

const ATTR_NAMES: Record<string, string> = {
  fillRule: "fill-rule",
  clipRule: "clip-rule",
  strokeWidth: "stroke-width",
  strokeLinecap: "stroke-linecap",
  strokeLinejoin: "stroke-linejoin",
  strokeMiterlimit: "stroke-miterlimit",
  fillOpacity: "fill-opacity",
};

function escapeAttr(v: unknown): string {
  return String(v).replace(/&/g, "&amp;").replace(/"/g, "&quot;");
}

/** One element of an icon's tree as SVG markup (string tags only). */
function markup(el: El): string {
  if (!el || typeof el !== "object") return "";
  if (Array.isArray(el)) return el.map((c) => markup(c as El)).join("");
  const { type, props } = el as {
    type: unknown;
    props: Record<string, unknown>;
  };
  if (typeof type !== "string") return "";
  const attrs = Object.entries(props)
    .filter(
      ([k, v]) =>
        k !== "children" &&
        k !== "style" &&
        (typeof v === "string" || typeof v === "number"),
    )
    .map(([k, v]) => ` ${ATTR_NAMES[k] ?? k}="${escapeAttr(v)}"`)
    .join("");
  const kids = props.children ?? (el as { children?: unknown }).children;
  const inner = Array.isArray(kids)
    ? kids.map((c) => markup(c as El)).join("")
    : markup(kids as El);
  return `<${type}${attrs}>${inner}</${type}>`;
}

/**
 * The store's glyph as standalone SVG markup, or null.
 *
 * react-icons glyphs render `IconBase` with the svg attributes in
 * `props.attr` and the paths as plain children, so the markup is read off
 * the returned element without rendering it. Our own glyphs (GameVault)
 * return an `<svg>` element directly.
 */
export function storeSvg(store: StoreId, color: string): string | null {
  try {
    const glyph = storeGlyph(store) as unknown as (p: object) => El;
    const el = glyph({ size: 12, color });
    if (!el) return null;
    const props = el.props ?? {};
    const attr = (props.attr ?? {}) as Record<string, unknown>;
    const viewBox =
      (attr.viewBox as string | undefined) ??
      (props.viewBox as string | undefined);
    if (!viewBox) return null;
    const kids = (props.children ?? (el as { children?: unknown }).children) as
      | El
      | El[];
    const body = Array.isArray(kids)
      ? kids.map((c) => markup(c)).join("")
      : markup(kids);
    if (!body) return null;
    return (
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${escapeAttr(
        viewBox,
      )}"` + ` fill="${escapeAttr(color)}" stroke="none">${body}</svg>`
    );
  } catch {
    return null;
  }
}

/** The rule set for the hero showing `appid` from `store`. */
export function heroChipCss(appid: number, store: StoreId): string {
  const name = (STORE_VISUALS[store]?.display_name ?? store).replace(
    /["\\]/g,
    "",
  );
  const svg = storeSvg(store, UI.text);
  const icon = svg
    ? `background: rgba(0, 0, 0, 0.6) url("data:image/svg+xml,${encodeURIComponent(
        svg,
      )}") no-repeat 8px center / 12px 12px;` + ` padding: 4px 8px 4px 26px;`
    : `background: rgba(0, 0, 0, 0.6); padding: 4px 8px;`;
  // The art's container: it holds the image's wrapper, which holds the img.
  const art = `div:has(> div > img[src*="/customimages/${appid}_hero"])`;
  return (
    `${art} { position: relative; }\n` +
    `${art}::after { content: "${name}"; position: absolute; inset-inline-start: 16px;` +
    ` bottom: 14px; ${icon} color: ${UI.text}; font-size: ${TEXT_MIN}px;` +
    ` font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;` +
    // A 1px black outline, so the name stays legible on bright art.
    ` text-shadow: -1px -1px 0 #000, 1px -1px 0 #000, -1px 1px 0 #000, 1px 1px 0 #000;` +
    ` line-height: 1.2; border-radius: 2px; pointer-events: none; z-index: 2; }\n`
  );
}

function bigPicture(): { doc: Document; path: string } | null {
  const win = gamepadMainWindow() as {
    BrowserWindow?: { document?: Document };
    m_history?: { location?: { pathname?: string } };
  } | null;
  const doc = win?.BrowserWindow?.document;
  if (!doc) return null;
  return { doc, path: win?.m_history?.location?.pathname ?? "" };
}

/**
 * Keeps the chip's stylesheet in step with the hero. Call `update` with the
 * hero's appid and store (or null when no download of ours is at the top);
 * it is cheap, and only touches the DOM when the rule text changes.
 */
export function createHeroStoreChip(): {
  update: (hero: { appid: number; store: StoreId } | null) => void;
  dispose: () => void;
} {
  let written = "";
  let doc: Document | null = null;

  const write = (css: string, target: Document | null) => {
    if (doc && doc !== target) {
      doc.getElementById(STYLE_ID)?.remove();
      written = "";
    }
    doc = target;
    if (!target || css === written) return;
    let style = target.getElementById(STYLE_ID) as HTMLStyleElement | null;
    if (!css) {
      style?.remove();
    } else {
      if (!style) {
        style = target.createElement("style");
        style.id = STYLE_ID;
        target.head.appendChild(style);
      }
      style.textContent = css;
    }
    written = css;
  };

  return {
    update(hero) {
      try {
        const bp = bigPicture();
        const onPage = !!bp && bp.path.startsWith(DOWNLOADS_ROUTE);
        const css =
          onPage && hero && hero.store !== ("steam" as StoreId)
            ? heroChipCss(hero.appid, hero.store)
            : "";
        write(css, bp?.doc ?? null);
      } catch {
        // Decoration only: never let it disturb the downloads feed.
      }
    },
    dispose() {
      try {
        write("", doc);
        doc?.getElementById(STYLE_ID)?.remove();
      } catch {
        /* window already gone */
      }
      doc = null;
    },
  };
}
