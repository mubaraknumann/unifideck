/**
 * The plugin's colour and size tokens, aligned to Steam's own UI.
 *
 * Every colour the plugin paints comes from here, so one meaning has one
 * colour: "connected" and "play" are Steam's green, "danger" is one red,
 * "needs attention" is one amber. Before this module the same meanings were
 * painted with five reds and five greens picked per file.
 *
 * Text on a saturated fill uses `onAccent` (dark) where white would fail
 * WCAG AA contrast — white on Steam's green is about 2.4:1.
 */

export const UI = {
  /** Steam's accent blue: Install, Resume, Update, links, progress. */
  blue: "#1a9fff",
  blueDark: "#1570b5",
  /** Steam's Play / connected green. */
  green: "#59bf40",
  greenDark: "#459e31",
  /** Needs attention: unresolved or out-of-sync state, warnings. */
  amber: "#f4b400",
  amberDark: "#d09100",
  /** Destructive fills and icons. White text on it passes AA at 16px+ bold. */
  danger: "#d94046",
  dangerDark: "#b8333a",
  /** Danger as text on a dark background (≈6:1 on #23262e). */
  dangerText: "#ff8a8a",

  /** Steam's achievement / trophy gold. */
  gold: "#ffc82c",
  /** Steam's rare-achievement orange. */
  rare: "#ffb84e",

  /** Primary text. */
  text: "#dcdedf",
  /** White, for text on a blue or danger fill and focus rings. */
  white: "#ffffff",
  /** Secondary text: metadata, captions (≈5.5:1 on #23262e). */
  muted: "#8f98a0",
  /** Brighter secondary text where `muted` sits on a tinted panel. */
  subtle: "#b8bcbf",
  /** Dark text for a light or saturated fill (green, amber, white). */
  onAccent: "#0f172a",
  /** Dark ring that keeps a white focus ring visible on any background. */
  focusShadow: "rgba(0, 0, 0, 0.7)",

  /** Translucent fills on dark panels. */
  fillFaint: "rgba(255, 255, 255, 0.05)",
  fillSoft: "rgba(255, 255, 255, 0.1)",
  fillStrong: "rgba(255, 255, 255, 0.18)",
} as const;

/** `rgba()` of a 6-digit hex token, for rings and tints. */
export function withAlpha(hex: string, alpha: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/**
 * Metacritic score colour. These are Metacritic's own bands, kept as-is so
 * the score reads as theirs; render the number in black on them (≥5:1).
 */
export function metacriticColor(score: number): string {
  if (score >= 75) return "#66cc33";
  if (score >= 50) return "#ffcc33";
  return "#ff0000";
}

/**
 * Smallest text the plugin renders. Steam's QAM bottoms out at 12px; below
 * that, metadata is unreadable on a 7" screen at arm's length.
 */
export const TEXT_MIN = 12;

/** Minimum height of a QAM button (WCAG 2.5.8 needs 24px; Steam uses 28+). */
export const TARGET_MIN_QAM = 28;
