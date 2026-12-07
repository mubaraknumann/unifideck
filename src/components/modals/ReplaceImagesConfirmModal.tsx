/**
 * ReplaceImagesConfirmModal — asks before "Replace all images" on one store.
 *
 * Replacing downloads every artwork kind again for the store's games and
 * overwrites what is on disk, including images the user set by hand in
 * Steam. Nothing protects those files, so this is the one place the user
 * can still say no. "Sync images" on the same store only fills gaps and
 * needs no confirmation.
 *
 * A footer-less `ModalRoot` with Cancel first, so the gamepad lands on the
 * safe choice (same layout as `UninstallConfirmModal`).
 */
import { FC } from "react";
import { DialogButton, Focusable, ModalRoot } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { FaExclamationTriangle } from "react-icons/fa";
import { UI } from "../../lib/ui-colors";

interface Props {
  /** The store's display name. */
  store: string;
  onConfirm: () => void;
  closeModal: () => void;
}

export const ReplaceImagesConfirmModal: FC<Props> = ({
  store,
  onConfirm,
  closeModal,
}) => {
  const { t } = useTranslation();
  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <div style={{ fontSize: 22, fontWeight: 500, marginBottom: 12 }}>
        {t("storeConnections.replaceImagesTitle", { store })}
      </div>
      <div
        style={{
          marginBottom: 20,
          color: UI.text,
          fontSize: 14,
          lineHeight: 1.5,
        }}
      >
        {t("storeConnections.replaceImagesBody")}
      </div>
      <Focusable
        flow-children="row"
        style={{ display: "flex", gap: 10, justifyContent: "flex-end" }}
      >
        <DialogButton onClick={closeModal} style={{ minWidth: 100 }}>
          {t("common.cancel")}
        </DialogButton>
        <DialogButton
          onClick={() => {
            closeModal();
            onConfirm();
          }}
          style={{
            minWidth: 100,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 6,
          }}
        >
          <FaExclamationTriangle color={UI.dangerText} />
          {t("storeConnections.replaceImagesConfirm")}
        </DialogButton>
      </Focusable>
    </ModalRoot>
  );
};
