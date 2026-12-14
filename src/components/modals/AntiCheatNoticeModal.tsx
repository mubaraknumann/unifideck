/**
 * AntiCheatNoticeModal — "this game needs an Easy Anti-Cheat Linux v2 host".
 *
 * Shown before installing a game that runs under Proton only on a machine
 * Epic's anti-cheat can attest: Secure Boot, kernel lockdown,
 * TPM 2.0, IOMMU, and not SteamOS. The install is the user's call, so the
 * modal informs and offers Epic's setup guide; it never blocks
 * (`services/store/anticheat-flow.tsx`).
 *
 * Pure presentational: the caller fetches the host status.
 */
import { FC } from "react";
import { ConfirmModal } from "@decky/ui";
import { useTranslation } from "react-i18next";

/** `get_anticheat_status` for a game it applies to. */
export interface AntiCheatHostStatus {
  eligible: boolean;
  steamos: boolean;
  /** Check names: `steamos`, `secure_boot`, `lockdown`, `tpm2`, `iommu`,
   *  `iommu_kargs`. */
  failed: string[];
  /** Kernel arguments Epic needs that the boot lacks (`intel_iommu=on`,
   *  `amd_iommu=on`: both, on every CPU). */
  missing_kargs: string[];
  guide_url: string;
}

interface Props {
  gameTitle: string;
  status: AntiCheatHostStatus;
  onConfirm: () => void;
  onOpenGuide: () => void;
  closeModal?: () => void;
}

const CHECK_KEYS: Record<string, string> = {
  secure_boot: "antiCheatModal.checks.secureBoot",
  lockdown: "antiCheatModal.checks.lockdown",
  tpm2: "antiCheatModal.checks.tpm2",
  iommu: "antiCheatModal.checks.iommu",
};

export const AntiCheatNoticeModal: FC<Props> = ({
  gameTitle,
  status,
  onConfirm,
  onOpenGuide,
  closeModal,
}) => {
  const { t } = useTranslation();
  const missing = status.failed
    .map((name) =>
      name === "iommu_kargs"
        ? t("antiCheatModal.checks.iommuKargs", {
            kargs: status.missing_kargs.join(" "),
          })
        : name in CHECK_KEYS
        ? t(CHECK_KEYS[name])
        : "",
    )
    .filter(Boolean)
    .join(", ");
  // Epic's anti-cheat service installs on the first launch behind a desktop
  // password prompt, which Gaming Mode cannot show.
  const description = status.steamos
    ? t("antiCheatModal.steamos", { title: gameTitle })
    : `${
        status.eligible
          ? t("antiCheatModal.ready", { title: gameTitle })
          : t("antiCheatModal.unsupported", { title: gameTitle, missing })
      } ${t("antiCheatModal.desktopFirst")}`;
  return (
    <ConfirmModal
      strTitle={t("antiCheatModal.title")}
      strDescription={description}
      strOKButtonText={t("antiCheatModal.install")}
      strMiddleButtonText={t("antiCheatModal.guide")}
      strCancelButtonText={t("common.cancel")}
      onOK={() => {
        onConfirm();
        closeModal?.();
      }}
      // The guide opens in a browser window: close the notice so it does
      // not sit over it. The install stops; the user sets up the PC first
      // and presses Install again.
      onMiddleButton={() => {
        onOpenGuide();
        closeModal?.();
      }}
      onCancel={closeModal}
      bHideCloseIcon={false}
    />
  );
};
