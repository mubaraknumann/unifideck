/**
 * show-toast — the one path every toast takes to the screen.
 *
 * Fields arrive already held to the toast budget by the translate helpers
 * (`toast-text.ts`), which never cut an interpolated value; they are shown
 * as given. ESLint bans `toaster.toast` anywhere but here.
 *
 * The achievement card (`showAchievementToast`) carries only names the
 * store sent (achievement, game, store), not text we translate; they are
 * left to the toast template's own one-line ellipsis, the way Steam's
 * achievement popup cuts a long name.
 */
import { toaster } from "@decky/api";
import { createElement, type ReactNode } from "react";
import { getAchievementIcon } from "../lib/steam-bridge/native-app-details";
import { StoreIcon } from "../components/shared/StoreIcon";
import { STORE_VISUALS, type StoreId } from "../types/store";
import { type ToastString, type ToastHeader } from "./toast-text";
import {
  inLogoBox,
  toastIcon,
  toastLogo,
  type ToastSeverity,
} from "./toast-art";
import { UI } from "../lib/ui-colors";

export interface ToastOptions {
  title: ToastHeader;
  body?: ToastString;
  /** The action's label, shown after the body when the toast is clickable. */
  subtext?: ToastString;
  duration: number;
  onClick?: () => void;
  /** Adds a severity glyph, so an error does not look like a success: the
   *  16-character budget leaves the words little room to say which it is. */
  severity?: ToastSeverity;
  /** The game the toast is about: its icon is the toast's picture. */
  gameTitle?: string;
}

/** Show a toast, its fields as the translate helpers made them. */
export function showToast(options: ToastOptions): void {
  const title: string = options.title;
  // On one line, as Steam's toasts are: Decky's pop-up draws no third line,
  // so a label sent as `subtext` never reached the plugin's users.
  const body = [options.body, options.subtext].filter(Boolean).join(" · ");
  try {
    toaster.toast({
      title,
      body,
      duration: options.duration,
      logo: toastLogo(options.gameTitle),
      icon: toastIcon(options.severity),
      ...(options.onClick ? { onClick: options.onClick } : {}),
    });
  } catch {
    console.log(`[Toast] ${title}: ${body}`);
  }
}

/** A name from a store, bounded so a hostile value cannot flood a toast. */
const NAME_LIMIT = 120;

function bounded(text: string): string {
  return text.length > NAME_LIMIT ? `${text.slice(0, NAME_LIMIT - 1)}…` : text;
}

export interface AchievementToastOptions {
  /** The achievement's name, as the store sent it. */
  name: string;
  /** The achievement's image URL; the game's icon stands in when empty. */
  icon?: string;
  store: string;
  gameTitle?: string;
  /** Share of players with it; under 10% draws Steam's rare glow. */
  rarity?: number | null;
  duration: number;
}

/** The popup's image: Steam's own achievement icon, so a rare one glows. */
function achievementLogo(options: AchievementToastOptions): ReactNode {
  const SteamIcon = getAchievementIcon();
  if (SteamIcon) {
    // As Steam's own achievement popup: the glow is drawn, not spun.
    return createElement(SteamIcon, {
      achievement: {
        name: options.name,
        hidden: false,
        icon_achieved: options.icon,
        icon_unachieved: options.icon,
      },
      unlocked: true,
      globalUnlockPercentage: options.rarity ?? undefined,
      pauseAnimation: true,
      size: "fill",
    });
  }
  return createElement("img", {
    src: options.icon,
    alt: "",
    style: { width: "100%", height: "100%", objectFit: "cover" },
  });
}

/**
 * A Steam-style achievement popup: the achievement's image on the left
 * (with Steam's glow when it is rare), the store logo and the game as the
 * header, and the achievement's name underneath.
 */
export function showAchievementToast(options: AchievementToastOptions): void {
  const store = options.store as StoreId;
  const storeName = STORE_VISUALS[store]?.display_name ?? options.store;
  // The store logo beside it already names the store; its name is only
  // the header when there is no game title.
  const header = options.gameTitle ? bounded(options.gameTitle) : storeName;
  try {
    toaster.toast({
      title: header,
      body: bounded(options.name),
      logo: options.icon
        ? inLogoBox(achievementLogo(options))
        : toastLogo(options.gameTitle),
      icon: createElement(StoreIcon, { store, size: 16, color: UI.white }), // i18n-ignore: an icon colour, not text
      duration: options.duration,
    });
  } catch {
    console.log(`[Toast] achievement: ${options.name} (${header})`);
  }
}
