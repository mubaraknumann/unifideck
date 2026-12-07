/**
 * CloudSaveConflictModal — picker when local and remote
 * cloud saves diverge.
 *
 * Three choices : keepLocal (push), keepRemote (pull), and
 * "Decide later" (cancel). B is the same as Decide later; there is no
 * footer "Confirm" that closes without a choice. Visual treatment ported from staging:
 * a yellow warning header, a side-by-side comparison panel
 * with desktop/cloud icons + timestamps + "newer" highlight,
 * and two prominent DialogButtons.
 */
import { FC } from "react";
import { DialogButton, Focusable, ModalRoot } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { FaCloud, FaDesktop, FaExclamationTriangle } from "react-icons/fa";
import { formatBytes, formatTimestamp } from "../../utils/format";
import { UI } from "../../lib/ui-colors";

interface SaveSnapshot {
  timestamp: number;
  file_count: number;
  total_bytes: number;
}

interface Props {
  gameTitle: string;
  local: SaveSnapshot;
  remote: SaveSnapshot;
  onKeepLocal: () => Promise<void> | void;
  onKeepRemote: () => Promise<void> | void;
  onCancel: () => void;
  closeModal: () => void;
}

export const CloudSaveConflictModal: FC<Props> = ({
  gameTitle,
  local,
  remote,
  onKeepLocal,
  onKeepRemote,
  onCancel,
  closeModal,
}) => {
  const { t } = useTranslation();
  const localNewer = local.timestamp >= remote.timestamp;
  const later = (): void => {
    onCancel();
    closeModal();
  };
  return (
    <ModalRoot onCancel={later} closeModal={later}>
      <div style={{ fontSize: 22, fontWeight: 500, marginBottom: 12 }}>
        {t("cloudSave.title")}
      </div>
      <div>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            marginBottom: 15,
            color: UI.amber,
          }}
        >
          <FaExclamationTriangle size={24} />
          <span style={{ fontSize: 14 }}>
            {t("cloudSave.description", { game: gameTitle })}
          </span>
        </div>
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 10,
            marginBottom: 20,
            backgroundColor: UI.fillFaint,
            padding: 15,
            borderRadius: 8,
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <FaDesktop size={16} /> <span>{t("cloudSave.local")}</span>
            </div>
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "flex-end",
              }}
            >
              <span
                style={{
                  color: localNewer ? UI.green : UI.subtle,
                  fontWeight: localNewer ? "bold" : "normal",
                }}
              >
                {formatTimestamp(local.timestamp)}{" "}
                {localNewer && t("cloudSave.newer")}
              </span>
              <span style={{ fontSize: 12, color: UI.subtle }}>
                {t("cloudSave.filesSize", {
                  count: local.file_count ?? 0,
                  size: formatBytes(local.total_bytes ?? 0),
                })}
              </span>
            </div>
          </div>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <FaCloud size={16} /> <span>{t("cloudSave.cloud")}</span>
            </div>
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "flex-end",
              }}
            >
              <span
                style={{
                  color: !localNewer ? UI.green : UI.subtle,
                  fontWeight: !localNewer ? "bold" : "normal",
                }}
              >
                {formatTimestamp(remote.timestamp)}{" "}
                {!localNewer && t("cloudSave.newer")}
              </span>
              <span style={{ fontSize: 12, color: UI.subtle }}>
                {t("cloudSave.filesSize", {
                  count: remote.file_count ?? 0,
                  size: formatBytes(remote.total_bytes ?? 0),
                })}
              </span>
            </div>
          </div>
        </div>
        {/* One row container, so left/right moves between the choices;
            loose buttons in a plain div are not reliably reachable with
            the D-pad. */}
        <Focusable
          flow-children="row"
          style={{
            display: "flex",
            gap: 10,
            justifyContent: "center",
            flexWrap: "wrap",
          }}
        >
          <DialogButton
            onClick={async () => {
              await onKeepRemote();
              closeModal();
            }}
            style={{
              minWidth: 140,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 8,
            }}
          >
            <FaCloud /> {t("cloudSave.useCloud")}
          </DialogButton>
          <DialogButton
            onClick={async () => {
              await onKeepLocal();
              closeModal();
            }}
            style={{
              minWidth: 140,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 8,
            }}
          >
            <FaDesktop /> {t("cloudSave.useLocal")}
          </DialogButton>
          <DialogButton onClick={later} style={{ minWidth: 120 }}>
            {t("cloudSave.decideLater")}
          </DialogButton>
        </Focusable>
      </div>
    </ModalRoot>
  );
};
