/**
 * Play-section focus styling + shared layout utilities.
 *
 * Single CSS payload injected once into <head>. Provides:
 *  - Brand-coloured gradient backgrounds for the five action
 *    buttons (`install`, `play`, `resume`, `stop`, `cancel`,
 *    `update`) on hover / gamepad-focus (`.gpfocus`) / active.
 *  - A `unifideck-slide` keyframe used by the indeterminate
 *    progress bar (extracting / verifying phases).
 *  - Layout helpers (`unifideck-play-row`, `unifideck-meta-strip`,
 *    `unifideck-icon-col`) so each variant component stays
 *    presentation-light.
 *
 * Class-scoped — does not touch any element Unifideck doesn't
 * render itself.
 */

import {
  playSectionClasses,
  basicAppDetailsSectionStylerClasses,
} from "../../lib/steam-bridge/steam-modules/named-classes";
import { UI, withAlpha } from "../../lib/ui-colors";

const STYLE_ID = "unifideck-play-focus-styles";

/** Marker class added to the App-Details inner container (in
 *  `AppDetailsPatch`) for non-Steam shortcuts. {@link nativeAppDetailsHideCss}
 *  scopes the native-section hides to subtrees carrying it, so Steam
 *  games (never marked) keep their native UI. */
export const HIDE_NATIVE_PLAY_MARKER = "unifideck-hide-native-play";

/**
 * CSS that hides Steam's native App-Details sections we replace for
 * shortcut pages: the native Play row AND the lower tabbed section
 * (Activity / Your Stuff / Community / Game Info — i.e. the whole
 * `AppDetailsContainer`, nav row + tab content).
 *
 * Steam ships *separate* app-details modules for desktop and Gaming
 * Mode (BPM / gamepadui), each with its own obfuscated class for the
 * native Play row:
 *   - Gaming Mode → `basicAppDetailsSectionStylerClasses.PlaySection`
 *     (the module `@decky/ui` matches on `AppDetailsRoot`)
 *   - Desktop     → `playSectionClasses.Container`
 * The tabbed section is `basicAppDetailsSectionStylerClasses
 * .AppDetailsContainer`. All rotate per Steam build, so they're
 * resolved at runtime. These sections render in a *different* subtree
 * from our injected wrapper (so they can't be removed in-tree);
 * instead the patch marks a common ancestor with
 * {@link HIDE_NATIVE_PLAY_MARKER} and these rules hide the targets
 * beneath it. Purely declarative — applies the instant they paint, no
 * RPC / CDP round-trip. We emit a rule for every class we can resolve
 * so the hide lands in whichever UI is rendering. Returns `""` (no-op)
 * if none resolve. `keepTabs` leaves the tabbed section visible, for a game
 * whose tabs Decky Metadata fills.
 *
 * Render it inline via `<style>` in our injected subtree (same pattern
 * as {@link PLAY_FOCUS_CSS} / `PlayShell`) so it lands in the right
 * CEF document.
 */
export function nativeAppDetailsHideCss(keepTabs = false): string {
  const classes = new Set<string>();
  const add = (v: unknown): void => {
    if (typeof v === "string" && v) classes.add(v);
  };
  // Native Play row (Gaming Mode + desktop variants).
  add(basicAppDetailsSectionStylerClasses().PlaySection);
  add(playSectionClasses().Container);
  // Lower tabbed section (Activity / Community / Game Info + content).
  if (!keepTabs) {
    add(basicAppDetailsSectionStylerClasses().AppDetailsContainer);
  }
  return Array.from(classes)
    .map(
      (c) =>
        `.${HIDE_NATIVE_PLAY_MARKER} [class*="${c}"]{display:none !important;}`,
    )
    .join("\n");
}

/**
 * Minimal position-only nudge for HLTB for Deck's "clean" / "clean-left"
 * BOX modes (`.hltb-info-clean`). HLTB positions that box with `top:-55vh`
 * — a float-hack calibrated for a LOW wrapper. Once `AppDetailsPatch`
 * relocates HLTB's wrapper up to the hero/Play seam (so the `default` /
 * `clean-default` BAR modes render at the hero bottom exactly like native),
 * that same `-55vh` overshoots and throws the box off the top of the
 * screen. We re-anchor it with `bottom` from the seam so it overlays the
 * hero / game logo instead — where the box is meant to sit.
 *
 * Position ONLY: HLTB's transparency (`rgba(14,20,27,0.5)`), box size, and
 * left/right side (`right:2.8vw` / `left:2.8vw`) are all left untouched, so
 * the box still looks exactly as the HLTB devs designed it. Scoped under
 * {@link HIDE_NATIVE_PLAY_MARKER} (Unifideck shortcuts only) and keyed on
 * HLTB's hard-coded class, so it no-ops gracefully if HLTB is absent or
 * renames it. The BAR modes need no CSS — relocation alone places them.
 */
export const HLTB_CLEAN_BOX_POSITION_CSS = `
.${HIDE_NATIVE_PLAY_MARKER} #hltb-for-deck .hltb-info-clean{
  top:auto !important;bottom:8px !important;
}
`;

/** Focus / hover styling for every Unifideck-rendered button.
 *  Exported so components can render it inline via `<style>` in
 *  their own subtree — the reliable way to get the rules into the
 *  right CEF document (the App-Details patch and the QuickAccess
 *  panel render in SEPARATE documents, and a `document.head`
 *  injection from one doesn't reach the other). Matches staging's
 *  ``<style>{buttonStyles}</style>`` pattern. */
export const PLAY_FOCUS_CSS = `
.unifideck-install-btn,
.unifideck-play-btn,
.unifideck-resume-btn,
.unifideck-stop-btn,
.unifideck-cancel-btn,
.unifideck-update-btn,
.unifideck-unsupported-btn,
.unifideck-icon-btn {
  transition: background 0.15s ease, filter 0.15s ease, transform 0.1s ease !important;
}

/* The primary action keeps its colour at rest, like Steam's own Play bar:
 * once focus moves to the icon buttons, the coloured button still says
 * which action is the main one. Focus adds a white ring on top. Cancel and
 * the unsupported button are secondary, so they stay neutral at rest. */
.unifideck-install-btn,
.unifideck-resume-btn,
.unifideck-update-btn {
  background: linear-gradient(135deg, ${UI.blue} 0%, ${
  UI.blueDark
} 100%) !important;
  color: ${UI.white} !important;
}
.unifideck-play-btn {
  background: linear-gradient(135deg, ${UI.green} 0%, ${
  UI.greenDark
} 100%) !important;
  color: ${UI.white} !important;
}
.unifideck-cancel-btn,
.unifideck-unsupported-btn {
  background: ${UI.fillSoft} !important;
}

/* Square icon buttons declare no background and no border-radius here, so
 * Steam's MenuButton class (applied via iconBtnClass in PlayMeta) supplies
 * them and a CSS Loader theme can restyle them — an !important of ours, or
 * an inline style, outranks every theme rule and was why our row stayed
 * square while themes rounded Steam's own buttons.
 *
 * padding IS pinned, and must stay pinned. Once we started wearing
 * MenuButton, DialogButton's own "10px 24px" padding won the cascade,
 * which on a 48px border-box leaves ZERO content width — the flex glyph
 * shrank to 0 and every icon rendered invisible. Steam's native buttons
 * carry 4-7px padding, but their glyph is a fixed 24px just like ours, so
 * padding 0 renders pixel-identically to native. No theme we have seen
 * touches padding on these.
 *
 * (Backticks are forbidden in this file's comments — they would close the
 * PLAY_FOCUS_CSS template literal.) */
.unifideck-install-btn { min-width: 200px; height: 48px; }
.unifideck-play-btn,
.unifideck-resume-btn,
.unifideck-update-btn,
.unifideck-unsupported-btn { min-width: 200px; height: 48px; }
.unifideck-stop-btn,
.unifideck-icon-btn { width: 48px; height: 48px; padding: 0 !important; }
.unifideck-cancel-btn { min-width: 160px; height: 44px; }

/* Icon sizing/colour to match vanilla Steam. Measured off the live client's
 * own app-details icon buttons: a 24px glyph in pure white inside a 48x48
 * button (50% fill). Left alone, react-icons default to 1em — 16px in our
 * 48px button (~33% fill) — and inherit DialogButton Secondary's dim
 * rgb(220,222,223), so ours read small and greyed next to Steam's.
 * Done in CSS rather than per-call-site size= props so every icon in the
 * row stays consistent (and new ones inherit it); CSS width/height beats
 * both react-icons' width/height ATTRIBUTES and any on our own inline
 * SVGs in components/shared/SteamIcons.tsx.
 *
 * flex-shrink:0 is load-bearing insurance, not decoration: the button is
 * a flex container, so ANY padding that squeezes its content box to under
 * 24px silently shrinks the glyph instead of overflowing it. That is
 * exactly how every icon went invisible once DialogButton's padding won
 * the cascade. With this, a padding regression can never blank the row. */
.unifideck-stop-btn > svg,
.unifideck-icon-btn svg {
  width: 24px;
  height: 24px;
  flex-shrink: 0;
  color: ${UI.white};
}
/* The composed cloud-in-sync check badge keeps its own small size. */
.unifideck-icon-btn svg.unifideck-cloud-badge {
  width: 11px;
  height: 11px;
}

/* Focus: a solid white inner ring on the coloured primary buttons, matched
 * on three signals so it lands wherever Steam attaches the focus marker:
 * the gamepad gpfocus class, native :focus, and :focus-within (when the
 * focusable node is a child of the element carrying our class). */
.unifideck-install-btn:hover,
.unifideck-install-btn:focus,
.unifideck-install-btn:focus-within,
.unifideck-install-btn.gpfocus,
.unifideck-resume-btn:hover,
.unifideck-resume-btn:focus,
.unifideck-resume-btn:focus-within,
.unifideck-resume-btn.gpfocus,
.unifideck-update-btn:hover,
.unifideck-update-btn:focus,
.unifideck-update-btn:focus-within,
.unifideck-update-btn.gpfocus,
.unifideck-play-btn:hover,
.unifideck-play-btn:focus,
.unifideck-play-btn:focus-within,
.unifideck-play-btn.gpfocus {
  filter: brightness(1.12) !important;
  box-shadow: 0 0 0 2px ${UI.white} inset !important;
}
.unifideck-cancel-btn:hover,
.unifideck-cancel-btn:focus,
.unifideck-cancel-btn:focus-within,
.unifideck-cancel-btn.gpfocus {
  background: linear-gradient(135deg, ${UI.danger} 0%, ${
  UI.dangerDark
} 100%) !important;
  color: ${UI.white} !important;
  box-shadow: 0 0 0 2px ${UI.white} inset !important;
}
.unifideck-stop-btn:hover,
.unifideck-stop-btn:focus,
.unifideck-stop-btn:focus-within,
.unifideck-stop-btn.gpfocus,
.unifideck-icon-btn:hover,
.unifideck-icon-btn:focus,
.unifideck-icon-btn:focus-within,
.unifideck-icon-btn.gpfocus {
  background: ${UI.white} !important;
  color: #1a1a1a !important;
}
.unifideck-stop-btn:hover svg,
.unifideck-stop-btn:focus svg,
.unifideck-stop-btn:focus-within svg,
.unifideck-stop-btn.gpfocus svg,
.unifideck-icon-btn:hover svg,
.unifideck-icon-btn:focus svg,
.unifideck-icon-btn:focus-within svg,
.unifideck-icon-btn.gpfocus svg {
  color: #1a1a1a !important;
  fill: #1a1a1a !important;
}
/* An Xbox PC row that cannot install: the button is disabled, so its
 * focus state stays muted grey. It still needs one, so a gamepad that
 * lands on it sees where it is. */
.unifideck-unsupported-btn:hover,
.unifideck-unsupported-btn:focus,
.unifideck-unsupported-btn:focus-within,
.unifideck-unsupported-btn.gpfocus {
  background: ${UI.fillStrong} !important;
  box-shadow: 0 0 0 2px ${withAlpha(UI.muted, 0.55)} inset !important;
}

.unifideck-install-btn:active,
.unifideck-cancel-btn:active,
.unifideck-play-btn:active,
.unifideck-resume-btn:active,
.unifideck-stop-btn:active,
.unifideck-update-btn:active,
.unifideck-icon-btn:active {
  filter: brightness(0.85) !important;
  transform: translateY(1px);
}

/* Indeterminate progress (extracting / verifying). */
.unifideck-progress-indeterminate {
  position: absolute;
  inset: 0;
  width: 40%;
  background: linear-gradient(90deg, transparent 0%, ${
    UI.blue
  } 50%, transparent 100%);
  animation: unifideck-slide 1.5s linear infinite;
}
/* Decorative indeterminate shimmer: the sweep direction is purely
   cosmetic and need not flip for RTL. */
@keyframes unifideck-slide {
  0%   { transform: translateX(-100%); } /* rtl-ignore */
  100% { transform: translateX(250%); } /* rtl-ignore */
}

/* QAM Downloads → Installed: Play / Update / Uninstall share one focus
 * treatment, so they behave alike under the thumbstick. Focus must be
 * obvious at arm's length on a handheld: a solid white ring with a dark
 * outer ring behind it (contrast whatever is underneath), plus a small
 * scale-up, which reads instantly even in peripheral vision. The fills
 * are set inline by the row. */
.unifideck-download-play-btn,
.unifideck-download-update-btn {
  transition: filter 0.15s ease, box-shadow 0.15s ease !important;
}
.unifideck-download-uninstall-btn {
  transition: background 0.15s ease, box-shadow 0.15s ease !important;
}
.unifideck-download-play-btn:hover,
.unifideck-download-play-btn:focus,
.unifideck-download-play-btn:focus-within,
.unifideck-download-play-btn.gpfocus,
.unifideck-download-update-btn:hover,
.unifideck-download-update-btn:focus,
.unifideck-download-update-btn:focus-within,
.unifideck-download-update-btn.gpfocus {
  filter: brightness(1.15) !important;
}
.unifideck-download-uninstall-btn:hover,
.unifideck-download-uninstall-btn:focus,
.unifideck-download-uninstall-btn:focus-within,
.unifideck-download-uninstall-btn.gpfocus {
  background: ${UI.white} !important;
  color: #23262e !important;
}
.unifideck-download-play-btn:hover,
.unifideck-download-play-btn:focus,
.unifideck-download-play-btn:focus-within,
.unifideck-download-play-btn.gpfocus,
.unifideck-download-update-btn:hover,
.unifideck-download-update-btn:focus,
.unifideck-download-update-btn:focus-within,
.unifideck-download-update-btn.gpfocus,
.unifideck-download-uninstall-btn:hover,
.unifideck-download-uninstall-btn:focus,
.unifideck-download-uninstall-btn:focus-within,
.unifideck-download-uninstall-btn.gpfocus {
  box-shadow:
    0 0 0 3px ${UI.white},
    0 0 0 6px ${UI.focusShadow} !important;
  transform: scale(1.05);
  /* position needed for z-index to apply, so the ring paints over the
     neighbouring button instead of being clipped by it. */
  position: relative;
  z-index: 1;
}

/* Spinning cloud icon while a save sync is in flight. */
@keyframes unifideck-cloud-spin {
  100% { transform: rotate(360deg); }
}
.unifideck-cloud-spin {
  animation: unifideck-cloud-spin 1s linear infinite;
}

/* Saves out of sync: an amber ring that pulses, drawn on a pseudo-element
 * and animated through opacity. (Animating unregistered custom properties,
 * as this used to, switches them in one step at 50%: it blinked.) Amber,
 * not green: green is the in-sync ring, and this state needs attention. */
.unifideck-breathe {
  position: relative;
}
.unifideck-breathe::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  pointer-events: none;
  background: ${withAlpha(UI.amber, 0.22)};
  box-shadow: 0 0 0 2px ${withAlpha(
    UI.amber,
    0.95,
  )} inset, 0 0 10px ${withAlpha(UI.amber, 0.6)};
  animation: unifideck-breathe 1.6s ease-in-out infinite;
}
.unifideck-breathe:hover::after,
.unifideck-breathe:focus::after,
.unifideck-breathe:focus-within::after,
.unifideck-breathe.gpfocus::after {
  display: none;
}
@keyframes unifideck-breathe {
  0%, 100% { opacity: 0.35; }
  50%      { opacity: 1; }
}

/* Reduced motion: every state change stays visible, only the movement
 * stops. The indeterminate bar holds still at 40%, the cloud stops
 * spinning (the sync icon alone still says "syncing"), and the
 * out-of-sync ring stays fully drawn instead of pulsing. */
@media (prefers-reduced-motion: reduce) {
  .unifideck-progress-indeterminate {
    animation: none;
    transform: none;
    background: ${UI.blue};
    opacity: 0.6;
  }
  .unifideck-cloud-spin { animation: none; }
  .unifideck-breathe::after { animation: none; opacity: 1; }
  .unifideck-download-play-btn,
  .unifideck-download-update-btn,
  .unifideck-download-uninstall-btn { transform: none !important; }
}
`;

/** Inject the focus CSS into <head> exactly once.
 *
 *  Prefer rendering {@link PLAY_FOCUS_CSS} inline via `<style>` in
 *  the component subtree (see PlayShell / DownloadsTab) — that's
 *  what reliably lands the rules in the right CEF document. This
 *  head-injection is kept as a harmless fallback. */
export function injectPlayFocusStyles(): void {
  if (typeof document === "undefined") return;
  if (document.getElementById(STYLE_ID)) return;

  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = PLAY_FOCUS_CSS;
  document.head.appendChild(style);
}
