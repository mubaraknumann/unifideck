/**
 * Access badges on a Microsoft library tile: "Game Pass", a cloud for
 * xCloud, "PC" for an Xbox PC (Xodus) install.
 *
 * One shortcut stands for every way to play a Microsoft title, so the tile
 * alone did not say whether a game streams, installs, or is borrowed from
 * Game Pass and would go if the subscription lapsed. The data comes with the
 * library row (`lib/microsoft-access.ts`).
 *
 * Rendered by the tile store-badge patch into the tile's icon row. That row
 * and its parent are unpositioned, so `position: absolute` anchors the
 * badges to the whole tile (the first positioned ancestor, read off the live
 * client 2026-12-09). They stay visible: the store logo only shows on
 * focus, but this is what to scan the grid by.
 */
import { createElement, type FC, type ReactElement } from "react";
import i18n from "i18next";
import { FaCloud } from "react-icons/fa";
import type { MicrosoftAccess } from "../microsoft-access";
import { TEXT_MIN, UI } from "../ui-colors";
import { STORE_VISUALS } from "../../types/store";

/** DOM marker on the badges (the kinds shown), for e2e checks. */
export const ACCESS_BADGE_ATTR = "data-unifideck-access";
export const ACCESS_BADGE_KEY = "unifideck-access-badge";

const INSET = 6;

const pill = {
  display: "inline-flex",
  alignItems: "center",
  height: 18,
  padding: "0 5px",
  borderRadius: 3,
  fontSize: TEXT_MIN,
  fontWeight: 700,
  lineHeight: 1,
  color: UI.white,
  background: "rgba(0, 0, 0, 0.78)",
  whiteSpace: "nowrap",
} as const;

function chip(key: string, label: string, content: ReactElement | string, background?: string): ReactElement {
  return createElement(
    "span",
    { key, title: label, "aria-label": label, role: "img", style: background ? { ...pill, background } : pill },
    content,
  );
}

/** The kinds a title shows, in display order. */
export function accessKinds(access: MicrosoftAccess): Array<"gamepass" | "cloud" | "pc"> {
  const kinds: Array<"gamepass" | "cloud" | "pc"> = [];
  if (access.gamePass) kinds.push("gamepass");
  if (access.cloud) kinds.push("cloud");
  if (access.pc) kinds.push("pc");
  return kinds;
}

export const AccessBadges: FC<{ access: MicrosoftAccess }> = ({ access }) => {
  try {
    const kinds = accessKinds(access);
    if (kinds.length === 0) return null;
    const t = i18n.t.bind(i18n);
    const chips = kinds.map((kind) => {
      if (kind === "gamepass") {
        return chip(kind, t("accessBadge.gamePass"), t("accessBadge.gamePass"),
          STORE_VISUALS.microsoft?.brand_color ?? UI.greenDark);
      }
      // The Store-page ribbon's words for the same two things.
      if (kind === "cloud") {
        return chip(kind, t("storeOwnership.noteCloud"), createElement(FaCloud, { size: 12, "aria-hidden": true }));
      }
      return chip(kind, t("storeOwnership.platformPc"), t("storeOwnership.platformPc"));
    });
    return createElement(
      "div",
      {
        [ACCESS_BADGE_ATTR]: kinds.join(","),
        style: {
          position: "absolute",
          top: INSET,
          left: INSET,
          right: INSET,
          display: "flex",
          flexWrap: "wrap",
          gap: 3,
          pointerEvents: "none",
          zIndex: 1,
        },
      } as Record<string, unknown>,
      ...chips,
    );
  } catch {
    return null;
  }
};
