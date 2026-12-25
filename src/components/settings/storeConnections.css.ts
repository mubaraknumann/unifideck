/**
 * Scoped CSS for the STORE CONNECTIONS rows and their options modal.
 *
 * Rendered ONCE by `StoreConnections`, not per row: the QAM is its own
 * CEF document, so the styles have to travel with the component, but
 * they only need to arrive once (same reason `play.css.ts` exists). The
 * options modal is its own document too, so it renders the block again.
 *
 * Each store is one row: icon, name, status, Sign in / Sign out, options
 * button (signed-in stores only). It opens `StoreOptionsModal`, which holds
 * the full-width actions, and has a fixed width so those rows line up; the
 * status takes only the room its text needs (capped), and the name gets the
 * rest. Either is cut off with an ellipsis before it can push the buttons.
 *
 * The focus ring is lifted from `play.css.ts`: solid white inner ring, dark
 * outer ring so it has contrast against any background.
 */

import { UI, TEXT_MIN, TARGET_MIN_QAM } from "../../lib/ui-colors";

export const STORE_ROW_CSS = `
.unifideck-store-row-header {
  display: flex;
  width: 100%;
  box-sizing: border-box;
  align-items: center;
  gap: 8px;
  /* Compact, but still a comfortable touch target. */
  min-height: 34px;
  padding-block: 2px;
  padding-inline: 6px;
  border-radius: 4px;
}
.unifideck-store-row-name {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 14px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.unifideck-store-row-header > :first-child {
  flex: 0 0 auto;
}
.unifideck-store-row-status {
  /* Sizes to its text, up to a cap, so the name gets whatever is left. An
     empty status takes no room at all. */
  flex: 0 1 auto;
  min-width: 0;
  max-width: 118px;
  font-size: ${TEXT_MIN}px;
  text-align: end;
  color: ${UI.muted};
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.unifideck-store-row-status:empty {
  display: none;
}
.unifideck-store-row-status.error {
  color: ${UI.dangerText};
}

/* Queued: a turning arrow instead of a word. Reduced motion keeps the
   arrow, standing still, so the state still shows. */
.unifideck-store-row-queued {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  overflow: visible;
}
.unifideck-store-row-queued svg {
  animation: unifideck-store-queued-spin 1.6s linear infinite;
}
@keyframes unifideck-store-queued-spin {
  to { transform: rotate(360deg); }
}
@media (prefers-reduced-motion: reduce) {
  .unifideck-store-row-queued svg { animation: none; }
}

/* The row's only focus target: the options button. */
.unifideck-store-row-options {
  /* Steam's DialogButton is width: 100% with its own min-width; pin it to a
     fixed column or it takes the whole row and squeezes the name away. */
  flex: 0 0 32px !important;
  width: 32px !important;
  min-width: 32px !important;
  max-width: 32px !important;
  height: ${TARGET_MIN_QAM}px !important;
  padding: 0 !important;
  margin: 0 !important;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
/* The Sign in / Sign out button keeps its own width beside the name. */
.unifideck-store-row-header .unifideck-store-auth-button {
  flex: 0 0 auto;
}

.unifideck-store-modal-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 18px;
  font-weight: 600;
  margin-bottom: 4px;
}

/* Actions sit under the title with the same side margins as a row, and a
   little room above the first button. */
.unifideck-store-row-actions {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-block: 10px;
  padding-inline: 6px;
}
.unifideck-store-row-actions .unifideck-store-action {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  min-width: 0;
}
.unifideck-store-row-detail {
  font-size: ${TEXT_MIN}px;
  color: ${UI.muted};
  overflow-wrap: anywhere;
}
.unifideck-store-row-detail.error {
  color: ${UI.dangerText};
}

/* Sign out is the one destructive action: red, inverting on focus. The
   disconnected state keeps Steam's neutral button, because it reads
   "Sign in". */
.unifideck-store-auth-button.connected {
  background-color: ${UI.danger} !important;
  color: ${UI.white};
}
.unifideck-store-auth-button.connected:focus,
.unifideck-store-auth-button.connected:focus-within,
.unifideck-store-auth-button.connected.gpfocus,
.unifideck-store-auth-button.connected:hover {
  color: ${UI.danger} !important;
  background-color: ${UI.white} !important;
}
/* "Sign out, uninstall games" in the sign-out dialog. The darker red, since
   its label is normal-weight text (5.9:1; the brighter one is 4.4:1). */
.unifideck-store-sign-out-uninstall {
  background-color: ${UI.dangerDark} !important;
  color: ${UI.white} !important;
}
.unifideck-store-sign-out-uninstall:focus,
.unifideck-store-sign-out-uninstall:focus-within,
.unifideck-store-sign-out-uninstall.gpfocus,
.unifideck-store-sign-out-uninstall:hover {
  color: ${UI.dangerDark} !important;
  background-color: ${UI.white} !important;
}
.unifideck-store-auth-button:focus,
.unifideck-store-auth-button:focus-within,
.unifideck-store-auth-button.gpfocus,
.unifideck-store-sign-out-uninstall:focus,
.unifideck-store-sign-out-uninstall:focus-within,
.unifideck-store-sign-out-uninstall.gpfocus {
  box-shadow:
    0 0 0 3px ${UI.white},
    0 0 0 6px ${UI.focusShadow} !important;
  position: relative;
  z-index: 1;
}

/* Replace all images overwrites images the user set by hand: its icon
   says "danger", the label keeps Steam's colour for contrast (same rule as
   the Uninstall button). */
.unifideck-store-replace-images svg {
  color: ${UI.dangerText};
}

/* The storefront stays disabled for a few seconds while Steam brings the
   window up. Dim it so the button doesn't look broken in the meantime. */
.unifideck-store-shop-button:disabled {
  opacity: 0.5;
}
`;
