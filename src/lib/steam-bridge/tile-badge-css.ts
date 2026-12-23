/**
 * CSS that joins our store logos and Steam's own compat badge into one pill.
 *
 * Both sit in the tile's `LibraryItemIcons` row, in either order: Steam's is
 * there on a native tile, and on a shortcut we add the same component, or
 * Decky Metadata does, after our tile patch has run. Each has its own background and an
 * auto margin, which pushed them to opposite ends of the tile.
 *
 * Every rule needs both badges in the row. Alone, ours keeps its own look,
 * status icon included.
 */

/** DOM marker on our badge (the stores it shows). */
export const BADGE_ATTR = "data-unifideck-badge";
/** DOM marker on the logos inside our badge. */
export const LOGOS_ATTR = "data-unifideck-logos";
/** On the copy of Steam's badge that we add to a shortcut's tile. */
export const OFFICIAL_CLASS = "unifideck-official-badge";

const STYLE_ID = "unifideck-tile-badge-css";
/** Opaque, because the halves overlap by a pixel to leave no seam. */
const PILL = "#0b0b0d";
/** Height of the joined pill (px): Steam's status icon plus a small margin. */
const PILL_HEIGHT = 26;
/** Store logos in the pill (px), to match Steam's status icon beside them. */
const LOGO_SIZE = 18;

const injected = new Set<HTMLStyleElement>();

/** The rules, or "" when a class is unknown on this Steam build. */
export function joinedBadgeCss(rowClass: string, iconClass: string): string {
  if (!rowClass || !iconClass) return "";
  const ours = `[${BADGE_ATTR}]`;
  const steams = `.${iconClass}:not(${ours})`;
  const row = `.${rowClass}:has(> ${ours}):has(> ${steams})`;
  const half = PILL_HEIGHT / 2;
  return [
    `${row}{column-gap:0 !important}`,
    // Steam gives the two containers different fixed heights, so stretching
    // them does nothing: every dimension that shows is set for both.
    `${row} > ${ours},${row} > ${steams}{display:flex !important;align-items:center !important;align-self:flex-end !important;box-sizing:border-box !important;height:${PILL_HEIGHT}px !important;min-height:0 !important;max-height:none !important;margin-block:0 !important;padding-block:0 !important;border:0 !important;background:${PILL} !important}`,
    `${row} > ${ours}{order:1;margin-inline-end:-1px !important;padding-inline:5px 1px !important;border-radius:${half}px 0 0 ${half}px !important}`,
    `${row} > ${steams}{order:2;margin-inline-start:0 !important;padding-inline:5px 4px !important;border-radius:0 ${half}px ${half}px 0 !important}`,
    `${row} > ${ours} > [${LOGOS_ATTR}]{line-height:1}`,
    `${row} > ${ours} > [${LOGOS_ATTR}] :is(svg,img){width:${LOGO_SIZE}px !important;height:${LOGO_SIZE}px !important}`,
    // The input icon (controller, keyboard) is a box inside Steam's badge.
    // Steam gives it `margin-top: auto`, made for a tile with the icon alone,
    // which here drops it to the bottom of the pill.
    `${row} > ${steams} > *{margin-block:auto !important}`,
    // Two of Steam's: Decky Metadata added one after us. Keep that one.
    `.${rowClass}:has(> ${steams}:not(.${OFFICIAL_CLASS})) > .${OFFICIAL_CLASS}{display:none !important}`,
    // Steam's badge has the status for this device; ours would repeat it.
    `${row} > ${ours} > :not([${LOGOS_ATTR}]){display:none !important}`,
  ].join("\n");
}

/** Add the rules to a document once. */
export function ensureBadgeCss(
  doc: Document,
  rowClass: string,
  iconClass: string,
): void {
  const css = joinedBadgeCss(rowClass, iconClass);
  if (!css) return;
  let style = doc.getElementById(STYLE_ID) as HTMLStyleElement | null;
  if (!style) {
    style = doc.createElement("style");
    style.id = STYLE_ID;
    doc.head.appendChild(style);
  }
  // Also when it was there: a previous plugin version may have written it.
  if (style.textContent !== css) style.textContent = css;
  injected.add(style);
}

export function removeBadgeCss(): void {
  injected.forEach((style) => style.remove());
  injected.clear();
}

/**
 * On the Downloads page the badge also shows when the row has gamepad focus.
 * Steam reveals it on `:hover` or when the capsule itself has `gpfocus`;
 * a Downloads row puts focus on the row around the capsule, so with the
 * D-pad the badge never appeared (read off the live client 2026-12-05).
 * Keyed on our own attribute, so of Steam's own badges it only touches one
 * that shares a pill with ours. Only `.gpfocus`, not `gpfocuswithin`: the
 * list holds that, and would show every row's badge at once.
 */
export function downloadsFocusCss(iconClass: string): string {
  const ours = `[${BADGE_ATTR}]`;
  const steams = iconClass ? `,.gpfocus :has(> ${ours}) > .${iconClass}` : "";
  return `.gpfocus ${ours}${steams}{opacity:1 !important}`;
}
