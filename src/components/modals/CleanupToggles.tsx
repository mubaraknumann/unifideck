/**
 * What a cleanup deletes besides shortcuts, sign-ins and caches: the
 * installed games and, only with them, the Proton files and saves. A kept
 * game still needs its prefix.
 */
import { FC } from "react";
import { ToggleField } from "@decky/ui";
import { useTranslation } from "react-i18next";
import type { CleanupChoice } from "../../services/full-cleanup";
import { SaveLossWarning } from "./SaveLossWarning";

export const DELETE_NEITHER: CleanupChoice = {
  deleteGames: false,
  deleteSaves: false,
};

interface Props {
  choice: CleanupChoice;
  onChange: (choice: CleanupChoice) => void;
}

export const CleanupToggles: FC<Props> = ({ choice, onChange }) => {
  const { t } = useTranslation();
  return (
    <>
      <ToggleField
        label={t("cleanup.deleteFilesLabel")}
        description={t("cleanup.deleteFilesDescription")}
        checked={choice.deleteGames}
        // Turning it off also drops the saves choice, which depends on it.
        onChange={(on) => onChange({ ...DELETE_NEITHER, deleteGames: on })}
      />
      {choice.deleteGames && (
        <ToggleField
          label={t("cleanup.deleteSavesLabel")}
          description={t("cleanup.deleteSavesDescription")}
          checked={choice.deleteSaves}
          onChange={(on) => onChange({ deleteGames: true, deleteSaves: on })}
        />
      )}
      {choice.deleteSaves && (
        <div style={{ marginTop: 12 }}>
          <SaveLossWarning text={t("cleanup.savesWarning")} />
        </div>
      )}
    </>
  );
};
