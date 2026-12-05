/**
 * ForceSyncModal — confirmation before a destructive force-sync.
 *
 * `forceSync()` discards cached library state and re-fetches
 * every entry from every connected store. Optionally it also
 * re-downloads all artwork (slow, bandwidth-heavy, and it replaces
 * artwork the user set by hand). This modal exposes both options so
 * users don't accidentally trigger the artwork re-sync.
 *
 * Pure presentational : the actual sync RPC is the caller's
 * responsibility — this modal only collects the user's choice
 * between two button actions.
 */
import { FC } from "react";
import { DialogButton, Focusable, ModalRoot } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { FaImage, FaSync } from "react-icons/fa";
import { UI } from "../../lib/ui-colors";

interface Props {
  onResyncArtwork: () => void;
  onKeepArtwork: () => void;
  closeModal?: () => void;
}

const buttonStyle = {
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  gap: 8,
} as const;

/**
 * Two-button picker on a footer-less `ModalRoot`: "Resync library, keep
 * artwork" first, so it is what the gamepad lands on and what a quick A
 * press does; "Resync everything (including artwork)" second, marked with
 * a danger-coloured icon. B closes without syncing.
 */
export const ForceSyncModal: FC<Props> = ({
  onResyncArtwork,
  onKeepArtwork,
  closeModal,
}) => {
  const { t } = useTranslation();

  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <div style={{ fontSize: 22, fontWeight: 500, marginBottom: 12 }}>
        {t("confirmModals.forceSyncTitle")}
      </div>
      <div
        style={{
          marginBottom: 20,
          color: UI.text,
          fontSize: 14,
          lineHeight: 1.5,
        }}
      >
        {t("confirmModals.forceSyncDescription")}
      </div>
      <Focusable
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 10,
        }}
      >
        <DialogButton
          onClick={() => {
            closeModal?.();
            onKeepArtwork();
          }}
          style={buttonStyle}
        >
          <FaSync /> {t("confirmModals.keepArtwork")}
        </DialogButton>
        <DialogButton
          onClick={() => {
            closeModal?.();
            onResyncArtwork();
          }}
          style={buttonStyle}
        >
          <FaImage color={UI.dangerText} /> {t("confirmModals.resyncArtwork")}
        </DialogButton>
      </Focusable>
    </ModalRoot>
  );
};
