/**
 * CleanupConfirmModal — asks what "Remove all Unifideck data" may delete.
 *
 * Shortcuts, artwork, sign-ins and caches always go. Two toggles add the
 * installed games and, only with them, the Proton files and saves: a kept
 * game still needs its prefix. What each choice keeps on disk is decided in
 * the backend (`core/cleanup_scope.py`).
 */
import { FC, useState } from "react";
import { ConfirmModal, ToggleField } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { SaveLossWarning } from "./SaveLossWarning";

export interface CleanupChoice {
  deleteGames: boolean;
  deleteSaves: boolean;
}

interface Props {
  onConfirm: (choice: CleanupChoice) => void;
  closeModal?: () => void;
}

const NOTHING: CleanupChoice = { deleteGames: false, deleteSaves: false };

export const CleanupConfirmModal: FC<Props> = ({ onConfirm, closeModal }) => {
  const { t } = useTranslation();
  const [choice, setChoice] = useState(NOTHING);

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
      <ToggleField
        label={t("cleanup.deleteFilesLabel")}
        description={t("cleanup.deleteFilesDescription")}
        checked={choice.deleteGames}
        // Turning it off also drops the saves choice, which depends on it.
        onChange={(on) => setChoice({ ...NOTHING, deleteGames: on })}
      />
      {choice.deleteGames && (
        <ToggleField
          label={t("cleanup.deleteSavesLabel")}
          description={t("cleanup.deleteSavesDescription")}
          checked={choice.deleteSaves}
          onChange={(on) => setChoice({ deleteGames: true, deleteSaves: on })}
        />
      )}
      {choice.deleteSaves && (
        <div style={{ marginTop: 12 }}>
          <SaveLossWarning text={t("cleanup.savesWarning")} />
        </div>
      )}
    </ConfirmModal>
  );
};
