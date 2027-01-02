/**
 * CleanupConfirmModal — asks what "Remove all Unifideck data" may delete.
 *
 * Shortcuts, artwork, sign-ins and caches always go. Two toggles add the
 * installed games and, only with them, the Proton files and saves: a kept
 * game still needs its prefix. What each choice keeps on disk is decided in
 * the backend (`core/cleanup_scope.py`).
 */
import { FC, useState } from "react";
import { ConfirmModal } from "@decky/ui";
import { useTranslation } from "react-i18next";
import type { CleanupChoice } from "../../services/full-cleanup";
import { CleanupToggles, DELETE_NEITHER } from "./CleanupToggles";

interface Props {
  onConfirm: (choice: CleanupChoice) => void;
  closeModal?: () => void;
}

export const CleanupConfirmModal: FC<Props> = ({ onConfirm, closeModal }) => {
  const { t } = useTranslation();
  const [choice, setChoice] = useState(DELETE_NEITHER);

  return (
    <ConfirmModal
      strTitle={t("cleanup.modalTitle")}
      strDescription={t("cleanup.modalDescription")}
      strOKButtonText={t("cleanup.confirmDelete")}
      strCancelButtonText={t("cleanup.cancel")}
      onOK={() => {
        closeModal?.();
        onConfirm(choice);
      }}
      onCancel={closeModal}
      bHideCloseIcon={false}
      bDestructiveWarning
    >
      <CleanupToggles choice={choice} onChange={setChoice} />
    </ConfirmModal>
  );
};
