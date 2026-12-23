/**
 * CloudSaveButton — cloud-save icon button in the Play-section icon row.
 *
 * Surfaces whether a GOG/Epic game has cloud saves and lets the user MANUALLY
 * pull (download) or push (upload) — see {@link CloudSaveModal}. Status is
 * fetched out-of-band via {@link useCloudSaveStatus} so it never blocks the
 * App-Details render. Renders nothing for stores without cloud-save sync.
 *
 * Icon / colour by state:
 *   syncing        → spinning sync icon (disabled)
 *   out-of-sync    → upload / download / warning icon by verdict, pulsing
 *                    amber ring (needs attention; green means in sync)
 *   in-sync        → cloud with a check, green tint
 *   check-connection → cloud with a muted ring (status unknown)
 *   no-support     → dim cloud, disabled (game has no cloud saves at all)
 *   unresolved     → cloud, amber tint (save location not found)
 *   default        → plain cloud
 */
import { FC, CSSProperties } from "react";
import { DialogButton } from "@decky/ui";
import { useTranslation } from "react-i18next";
import {
  FaCheck,
  FaCloud,
  FaCloudDownloadAlt,
  FaCloudUploadAlt,
  FaExclamationTriangle,
  FaSyncAlt,
} from "react-icons/fa";
import { UI, withAlpha } from "../../lib/ui-colors";
import { iconBtnStyle, iconBtnClass } from "./PlayMeta";
import {
  cloudSaveViewLine,
  useCloudSaveView,
} from "../../hooks/useCloudSaveView";

interface Props {
  store: string;
  gameId: string;
  gameTitle: string;
  /** Steam's class for the box around each native play-bar button. Given
   *  only there: the button is then wrapped in it, and a game without cloud
   *  saves gets no button instead of a disabled one. */
  containerClass?: string;
}

/**
 * Cloud glyph with a small check badge — the "local and cloud agree" state.
 *
 * react-icons has no cloud-check in the Fa set, so the badge is composed.
 * Both glyphs are plain `svg`s, so the existing `.unifideck-icon-btn svg`
 * focus rules recolour them together.
 */
export const CloudInSyncIcon: FC = () => (
  <span
    style={{
      position: "relative",
      display: "inline-flex",
      alignItems: "center",
      justifyContent: "center",
    }}
  >
    <FaCloud />
    <FaCheck
      className="unifideck-cloud-badge"
      style={{
        position: "absolute",
        right: -4,
        bottom: -3,
        // Punch the badge out of the button fill so it stays legible against
        // the cloud behind it, in both the resting and focused palettes.
        filter: "drop-shadow(0 0 2px rgba(0,0,0,0.9))",
      }}
    />
  </span>
);

export const CloudSaveButton: FC<Props> = ({
  store,
  gameId,
  gameTitle,
  containerClass,
}) => {
  const { t } = useTranslation();
  // The status reading (and the Download/Upload result toasts) is shared
  // with the native play bar's cloud line: see useCloudSaveView.
  const view = useCloudSaveView(store, gameId, gameTitle);
  const native = containerClass !== undefined;
  if (!view.visible || (native && view.state === "no-support")) return null;

  // The words are the status line's (cloud-save-line.ts); only the icon and
  // the tint are this button's own.
  const line = cloudSaveViewLine(view);
  const label = line ? t(line.key) : t("play.cloudSave.noCloudSupport");
  let icon = <FaCloud />;
  let tintRing: string | undefined;
  switch (view.state) {
    case "syncing":
      icon = <FaSyncAlt className="unifideck-cloud-spin" />;
      tintRing = withAlpha(UI.blue, 0.55);
      break;
    case "unresolved":
      tintRing = withAlpha(UI.amber, 0.55);
      break;
    case "out-of-sync":
      // The icon names the action that fixes it: upload when this device
      // has the newer saves, download when the cloud does.
      icon =
        view.verdict === "local_newer" ? (
          <FaCloudUploadAlt />
        ) : view.verdict === "conflict" ? (
          <FaExclamationTriangle />
        ) : (
          <FaCloudDownloadAlt />
        );
      break;
    case "check-connection":
      tintRing = withAlpha(UI.muted, 0.55);
      break;
    case "in-sync":
      icon = <CloudInSyncIcon />;
      // Beside Steam's plain buttons the check alone says it.
      if (!native) tintRing = withAlpha(UI.green, 0.55);
      break;
    default:
      break;
  }

  const style: CSSProperties = {
    ...iconBtnStyle,
    ...(tintRing ? { boxShadow: `0 0 0 2px ${tintRing} inset` } : {}),
    ...(view.state === "no-support" ? { opacity: 0.5 } : {}),
  };

  const button = (
    <DialogButton
      className={iconBtnClass(
        "unifideck-icon-btn",
        view.state === "out-of-sync" ? "unifideck-breathe" : "",
      )}
      style={style}
      disabled={view.disabled}
      onClick={view.open}
      aria-label={label}
    >
      {icon}
    </DialogButton>
  );
  return native ? (
    <div className={containerClass} data-unifideck-cloud="">
      {button}
    </div>
  ) : (
    button
  );
};
