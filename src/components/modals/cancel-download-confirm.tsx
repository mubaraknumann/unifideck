/**
 * The "cancel this download?" confirmation, shared by every surface that
 * can cancel one: the game page, the QAM Downloads tab and Steam's own
 * Downloads page. A cancel discards partial files, so one stray press on
 * any of them must never throw a download away.
 */
import { ConfirmModal, showModal } from "@decky/ui";
import i18n from "i18next";
import type { DownloadItem } from "../../types/downloads";

/** Shows the confirmation; resolves true when the user confirms. */
export function confirmCancelDownload(
  download: DownloadItem,
): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const settle = (ok: boolean): void => {
      if (settled) return;
      settled = true;
      resolve(ok);
    };
    // A queued game has not started, so it gets its own wording.
    const queued = download.status === "queued" || download.status === "paused";
    const title = download.game_title;
    showModal(
      <ConfirmModal
        strTitle={
          queued
            ? i18n.t("play.removeConfirmTitle")
            : i18n.t("play.cancelConfirmTitle")
        }
        strDescription={
          queued
            ? i18n.t("play.removeConfirmBody", { title })
            : i18n.t("play.cancelConfirmBody", { title })
        }
        strOKButtonText={
          queued
            ? i18n.t("downloads.removeFromQueue")
            : i18n.t("play.cancelConfirmConfirm")
        }
        strCancelButtonText={
          queued
            ? i18n.t("play.removeConfirmCancel")
            : i18n.t("play.cancelConfirmCancel")
        }
        bDestructiveWarning
        onOK={() => settle(true)}
        onCancel={() => settle(false)}
        closeModal={() => settle(false)}
      />,
    );
  });
}
