/**
 * The red box shown when deleting Proton files would also delete saves.
 * Shared by the uninstall, store sign-out and cleanup dialogs.
 */
import { FC } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { FaExclamationTriangle } from "react-icons/fa";
import { UI, withAlpha } from "../../lib/ui-colors";

/** The warning's body: counts saves that have not uploaded, when any. */
export function prefixWarningText(t: TFunction, unuploaded: number): string {
  return unuploaded > 0
    ? t("uninstallModal.unuploadedBody", { count: unuploaded })
    : t("uninstallModal.warningBody");
}

export const SaveLossWarning: FC<{ unuploaded?: number; text?: string }> = ({
  unuploaded = 0,
  text,
}) => {
  const { t } = useTranslation();
  return (
    <div
      role="alert"
      style={{
        display: "flex",
        alignItems: "flex-start",
        gap: 10,
        padding: 12,
        backgroundColor: withAlpha(UI.danger, 0.15),
        borderRadius: 8,
        marginBottom: 16,
        border: `1px solid ${withAlpha(UI.danger, 0.35)}`,
      }}
    >
      <FaExclamationTriangle
        style={{ color: UI.dangerText, marginTop: 2, flexShrink: 0 }}
      />
      <div style={{ color: UI.dangerText, fontSize: 13, lineHeight: 1.4 }}>
        <strong>{t("uninstallModal.warningTitle")}</strong>{" "}
        {text ?? prefixWarningText(t, unuploaded)}
      </div>
    </div>
  );
};
