/**
 * CleanupSection — entrypoint for the destructive "wipe every
 * Unifideck shortcut, artwork, auth token, and cache" flow.
 *
 * Opens a Decky `ConfirmModal` (CleanupConfirmModal) carrying the
 * destructive-mode toggle. On confirm, hits `perform_full_cleanup`,
 * wipes Steam in-memory shortcut state for each removed app_id,
 * deletes the `[Unifideck] *` Steam Collections, and reports
 * accurate counts via a toast.
 */
import { FC, useState } from "react";
import { ButtonItem, showModal } from "@decky/ui";
import { PanelSection, PanelSectionRow } from "../shared/QamSection";
import { useTranslation } from "react-i18next";
import { useToast } from "../../hooks/useToast";
import { toastText, headerText } from "../../services/toast-text";
import { isAppRunning } from "../../lib/steam-bridge/kit/navigation";
import {
  runFullCleanup,
  type CleanupChoice,
} from "../../services/full-cleanup";
import { HostCleanupRows } from "../../platform/HostCleanupRows";
import { CleanupConfirmModal } from "../modals/CleanupConfirmModal";

export const CleanupSection: FC = () => {
  const { t } = useTranslation();
  const toast = useToast();
  const [loading, setLoading] = useState(false);

  const runCleanup = async (choice: CleanupChoice) => {
    // Feedback on confirm — the backend wipe can take several seconds.
    // Deferred a beat on purpose: ConfirmModal fires onOK → onConfirm
    // synchronously *during* its close animation, and Decky's toaster
    // swallows toasts raised mid-teardown (the later success toast only
    // survives because it fires after the await). Letting the modal fully
    // unmount first makes the "started" toast actually appear.
    setTimeout(
      () =>
        toast.info(
          headerText("toasts.header.fullReset"),
          toastText("toasts.cleanupStartedMessage"),
        ),
      400,
    );
    setLoading(true);
    const result = await runFullCleanup(choice)
      .catch((e) => {
        console.error("[Cleanup] reset failed:", e);
        return null;
      })
      .finally(() => setLoading(false));
    if (!result) {
      toast.error(
        headerText("toasts.header.fullReset"),
        toastText("toasts.deleteFailed"),
      );
      return;
    }
    const totalTouched =
      result.deleted_games +
      result.deleted_artwork_count +
      result.logged_out_count +
      result.deleted_stray_files_count +
      (result.deleted_residual_count ?? 0);
    if (result.failed_folders?.length) {
      console.error("[Cleanup] folders not deleted:", result.failed_folders);
      toast.error(
        headerText("toasts.header.fullReset"),
        toastText("toasts.cleanupPartial"),
      );
    } else if (totalTouched === 0) {
      toast.info(
        headerText("toasts.header.fullReset"),
        toastText("toasts.cleanupNoop"),
      );
    } else {
      toast.success(
        headerText("toasts.header.fullReset"),
        toastText("toasts.cleanupSuccessfulMessage"),
      );
    }
  };

  const handleClick = () => {
    if (isAppRunning()) {
      toast.error(
        headerText("toasts.header.fullReset"),
        toastText("toasts.auth.closeGameFirst"),
      );
      return;
    }
    showModal(<CleanupConfirmModal onConfirm={runCleanup} />);
  };

  return (
    <PanelSection title={t("cleanup.title")}>
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={handleClick} disabled={loading}>
          {loading ? t("cleanup.deleting") : t("cleanup.removeAll")}
        </ButtonItem>
      </PanelSectionRow>
      <HostCleanupRows />
    </PanelSection>
  );
};
