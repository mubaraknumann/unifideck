/**
 * NativeAppButtons: our extra icon buttons in Steam's `AppButtons` row.
 *
 * Steam's own controller and gear buttons stay as they are. After them come
 * cloud saves, then Uninstall (trash) for an installed game, so each is one
 * press left or right away; the gear menu offers Uninstall too. They sit in
 * Steam's `MenuButtonContainer`, so they take the same spacing and theme
 * rules as the buttons beside them.
 *
 * Cloud saves used to be a line under the play bar in Steam's
 * `CloudStatusRow`. Themes that move that row up beside the buttons leave
 * room for Steam's two, so with Uninstall there it covered the controller
 * button, and it was reachable only with Down.
 */
import { FC } from "react";
import { ConfirmModal, DialogButton, showModal } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { FaCloud, FaTrash } from "react-icons/fa";
import { DownloadProvider } from "../../contexts/DownloadContext";
import { usePlayActions } from "../../hooks/usePlayActions";
import { usePlaySection } from "../../hooks/usePlaySection";
import { useGameInfo } from "../../hooks/useGameInfo";
import {
  usesXboxSaveLine,
  useXboxSaveStatus,
  xboxSaveLine,
} from "../../hooks/useXboxSaveStatus";
import {
  getNativeClasses,
  steamText,
} from "../../lib/steam-bridge/native-app-details";
import {
  CloudInSyncIcon,
  CloudSaveButton,
} from "../../components/play/CloudSaveButton";
import type { Game } from "../../types/api";
import { iconBtnClass, iconBtnStyle } from "../../components/play/PlayMeta";
import { PLAY_FOCUS_CSS } from "../../components/play/play.css";

const UninstallButton: FC<{ appId: number }> = ({ appId }) => {
  const { t } = useTranslation();
  const state = usePlaySection(appId);
  const actions = usePlayActions(appId);
  const installed =
    state.kind === "installed" ||
    (state.kind === "pc-unsupported" && state.installed);
  if (!installed) return null;
  return (
    <div
      className={getNativeClasses().playBar.MenuButtonContainer}
      data-unifideck-uninstall=""
    >
      <DialogButton
        className={iconBtnClass()}
        style={iconBtnStyle}
        disabled={actions.isWorking}
        onClick={actions.uninstall}
        aria-label={t("play.uninstall")}
      >
        <FaTrash />
      </DialogButton>
    </div>
  );
};

/** Xbox PC: its runtime syncs inside the game, so this only says how the
 *  saves stand; there is nothing to download or upload from here. */
const XboxCloudButton: FC<{ game: Game }> = ({ game }) => {
  const { t } = useTranslation();
  const status = useXboxSaveStatus(game.id);
  const line = status?.applicable ? xboxSaveLine(status.state) : null;
  if (!line) return null;
  const title = t("play.cloudSave.label");
  const text = line.token ? steamText(line.token, t(line.key)) : t(line.key);
  return (
    <div
      className={getNativeClasses().playBar.MenuButtonContainer}
      data-unifideck-cloud=""
    >
      <DialogButton
        className={iconBtnClass()}
        style={iconBtnStyle}
        onClick={() =>
          showModal(
            <ConfirmModal
              strTitle={title}
              strDescription={text}
              bAlertDialog
            />,
          )
        }
        aria-label={`${title}: ${text}`}
      >
        {status?.state === "in_sync" ? <CloudInSyncIcon /> : <FaCloud />}
      </DialogButton>
    </div>
  );
};

const CloudButton: FC<{ appId: number }> = ({ appId }) => {
  const { data: game } = useGameInfo(appId);
  if (!game) return null;
  return usesXboxSaveLine(game) ? (
    <XboxCloudButton game={game} />
  ) : (
    <CloudSaveButton
      store={game.store}
      gameId={game.id}
      gameTitle={game.title}
      containerClass={getNativeClasses().playBar.MenuButtonContainer}
    />
  );
};

export const NativeAppButtons: FC<{ appId: number }> = ({ appId }) => (
  <DownloadProvider>
    {/* Our icon-button rules (padding 0, 24 px glyph, focus states):
        without them Steam's DialogButton padding squeezes the glyph to
        0 px wide. Scoped to `unifideck-*`, inline so they land in this
        document. */}
    <style>{PLAY_FOCUS_CSS}</style>
    <CloudButton appId={appId} />
    <UninstallButton appId={appId} />
  </DownloadProvider>
);
