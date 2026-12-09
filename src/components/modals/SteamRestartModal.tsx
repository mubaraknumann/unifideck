/**
 * SteamRestartModal — prompts the user to restart Steam.
 *
 * Shown after a flow that writes to shortcuts.vdf : Steam
 * caches the file at startup, so changes only become visible
 * post-restart. The modal explains why and offers a
 * SteamClient.User.StartRestart call (Steam's own restart
 * path). Restart-on-demand: never restart automatically.
 */
import { FC } from "react";
import { ConfirmModal } from "@decky/ui";
import { useTranslation } from "react-i18next";

/** Steam's user API, as observed; neither call is in the typings. */
interface SteamUserApi {
  StartRestart?: (force: boolean) => void;
  StartShutdown?: (force: boolean) => void;
}

/**
 * Restart Steam through Steam itself.
 *
 * `StartRestart` brings Steam back on its own. `StartShutdown` only
 * stops it: SteamOS's Gaming Mode session starts it again, but a Flatpak
 * Steam (Anatase, issue #531) stays closed. Shutdown is kept as the
 * fallback for a client without `StartRestart`.
 */
export function restartSteam(): void {
  const user = (window as { SteamClient?: { User?: SteamUserApi } })
    .SteamClient?.User;
  if (typeof user?.StartRestart === "function") {
    user.StartRestart(false);
  } else {
    user?.StartShutdown?.(false);
  }
}

/** Props. */
interface Props {
  closeModal?: () => void;
  store?: string;
  /** Why a restart is needed; picks the title. Defaults to a library sync. */
  reason?: "sync" | "cleanup" | "migrate";
}

/**
 * Modal shown after operations that require Steam to
 * restart for changes to apply (shortcut creation, VDF
 * mutation). Offers a Restart-now button that calls
 * `SteamClient.User.StartRestart`.
 *
 * Title + description are derived from `reason`/`store` so a
 * single component covers sync, cleanup, and per-store flows.
 */
export const SteamRestartModal: FC<Props> = ({ closeModal, store, reason }) => {
  const { t } = useTranslation();
  const title =
    reason === "cleanup"
      ? t("confirmModals.steamRestartCleanupTitle")
      : reason === "migrate"
      ? t("restart.migrateTitle")
      : t("restart.title");
  const description =
    reason === "cleanup"
      ? t("confirmModals.steamRestartCleanupDescription")
      : store
      ? t("confirmModals.steamRestartDescriptionStore", { store })
      : t("restart.body");
  return (
    <ConfirmModal
      strTitle={title}
      strDescription={description}
      strOKButtonText={t("restart.confirm")}
      strCancelButtonText={t("restart.later")}
      onOK={() => {
        restartSteam();
        closeModal?.();
      }}
      onCancel={() => closeModal?.()}
    />
  );
};
