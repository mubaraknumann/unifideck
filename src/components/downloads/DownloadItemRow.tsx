/**
 * DownloadItemRow — single row in the downloads queue.
 *
 * Three variants :
 *  - "current"  : progress bar + speed + ETA, Pause and Cancel
 *  - "queued"   : title, Resume when held (paused), remove-from-queue
 *  - "finished" : a failed download: why it failed, Retry and Dismiss.
 *                 (Completed downloads are not listed; the game shows up
 *                 under "Installed" instead.)
 *
 * The variant is passed by the parent (DownloadsTab) and
 * picks the appropriate rendering. All three variants share
 * the same StoreIcon + title prefix.
 */
import { FC, useState } from "react";
import { ButtonItem, DialogButton, Focusable } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { useGameActions } from "../../hooks/useGameActions";
import { useCancelDownload } from "../../hooks/usePlayActions";
import { useInstallFlow } from "../../hooks/useInstallFlow";
import { useToast } from "../../hooks/useToast";
import { SteamBridge } from "../../lib/steam-bridge";
import { downloadRpc } from "../../lib/steam-bridge/steam-downloads";
import { StoreIcon } from "../shared/StoreIcon";
import { describeDownloadFailure } from "../../lib/download-errors";
import { toastText, headerText } from "../../services/toast-text";
import { UI, TEXT_MIN, TARGET_MIN_QAM } from "../../lib/ui-colors";
import type { Game } from "../../types/api";
import type { DownloadItem } from "../../types/downloads";
import { DownloadProgressRow } from "./DownloadProgressRow";

/** Props. */
interface Props {
  item: DownloadItem;
  variant: "current" | "queued" | "finished";
  /** The library row for a failed download, so Retry can run the normal
   *  install flow (storage, language, claims). Absent when the game is no
   *  longer in the library; Retry is then hidden. */
  game?: Game;
}

const bridge = new SteamBridge();

const SMALL_BTN = {
  height: TARGET_MIN_QAM,
  padding: "0 12px",
  fontSize: TEXT_MIN,
  width: "auto",
  minWidth: 0,
  flex: "1 1 0",
} as const;

/**
 * One row of the downloads tab. Renders the title, progress, failure
 * reason and the actions that apply to the variant.
 */
export const DownloadItemRow: FC<Props> = ({ item, variant, game }) => {
  const { t } = useTranslation();
  const actions = useGameActions(bridge);
  const cancelDownload = useCancelDownload(actions);
  const installFlow = useInstallFlow(bridge);
  const toast = useToast();
  const [pending, setPending] = useState(false);

  // Pause / resume / dismiss go through the same RPCs Steam's own
  // Downloads page uses for our rows, so both surfaces agree.
  const run = async (op: () => Promise<unknown>): Promise<void> => {
    setPending(true);
    try {
      await op();
    } catch (e) {
      console.error("[DownloadItemRow] action failed:", e);
      toast.error(
        headerText("toasts.header.download"),
        toastText("toasts.actionFailed"),
      );
    } finally {
      setPending(false);
    }
  };

  const failure =
    variant === "finished" && item.status === "failed"
      ? describeDownloadFailure(item.error_message, t)
      : null;
  const busy = pending || actions.isWorking || installFlow.isWorking;

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        gap: 6,
        padding: 6,
      }}
    >
      {/* Title row — full width, never competes with badges or
          status text. One line with an ellipsis: the progress row
          below carries the detail. */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 6,
          minWidth: 0,
        }}
      >
        <StoreIcon store={item.store} size={14} />
        <span
          style={{
            flex: 1,
            fontSize: 14,
            fontWeight: 700,
            minWidth: 0,
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {item.game_title}
        </span>
      </div>

      {failure && (
        <>
          <span
            style={{
              fontSize: 13,
              color: UI.dangerText,
              lineHeight: 1.35,
              wordBreak: "break-word",
            }}
          >
            {failure.text}
          </span>
          {failure.detail && (
            <span
              style={{
                fontSize: TEXT_MIN,
                color: UI.muted,
                lineHeight: 1.35,
                wordBreak: "break-word",
                // Raw tool output can run long; two lines is enough to
                // recognise it, Capture Logs has the rest.
                display: "-webkit-box",
                WebkitLineClamp: 2,
                WebkitBoxOrient: "vertical",
                overflow: "hidden",
              }}
            >
              {failure.detail}
            </span>
          )}
          <Focusable flow-children="row" style={{ display: "flex", gap: 8 }}>
            {game && (
              <DialogButton
                style={SMALL_BTN}
                disabled={busy}
                onClick={() => void installFlow.start(game)}
              >
                {t("downloads.retry")}
              </DialogButton>
            )}
            <DialogButton
              style={SMALL_BTN}
              disabled={busy}
              onClick={() => void run(() => downloadRpc.clearHistory(item))}
            >
              {t("downloads.dismiss")}
            </DialogButton>
          </Focusable>
        </>
      )}

      {variant === "current" && (
        <>
          <DownloadProgressRow download={item} />
          {/* Pause first: it is the non-destructive way to stop, and
              Cancel (which discards partial files) asks before it acts. */}
          <Focusable flow-children="row" style={{ display: "flex", gap: 8 }}>
            <DialogButton
              style={SMALL_BTN}
              disabled={busy}
              onClick={() => void run(() => downloadRpc.pause(item))}
            >
              {t("downloads.pause")}
            </DialogButton>
            <DialogButton
              style={SMALL_BTN}
              disabled={busy}
              onClick={() => cancelDownload(item)}
            >
              {t("downloads.cancel")}
            </DialogButton>
          </Focusable>
        </>
      )}
      {variant === "queued" && item.status === "paused" && (
        <ButtonItem
          layout="below"
          disabled={busy}
          onClick={() => void run(() => downloadRpc.resume(item, true))}
        >
          {t("downloads.resume")}
        </ButtonItem>
      )}
      {variant === "queued" && (
        <ButtonItem
          layout="below"
          disabled={busy}
          onClick={() => cancelDownload(item)}
        >
          {t("downloads.removeFromQueue")}
        </ButtonItem>
      )}
    </div>
  );
};
