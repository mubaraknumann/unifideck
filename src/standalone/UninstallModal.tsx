/**
 * Uninstalls the Unifideck app. Keeping the data is the default; without it
 * the dialog offers the same choices as "Remove all Unifideck data".
 */
import { FC, useState } from "react";
import {
  DialogButton,
  Focusable,
  ModalRoot,
  ToggleField,
  showModal,
} from "@decky/ui";
import { useTranslation } from "react-i18next";
import {
  CleanupToggles,
  DELETE_NEITHER,
} from "../components/modals/CleanupToggles";
import { runFullCleanup } from "../services/full-cleanup";
import { post } from "./host";

export const UninstallModal: FC<{ closeModal?: () => void }> = ({
  closeModal,
}) => {
  const { t } = useTranslation();
  const [keep, setKeep] = useState(true);
  const [choice, setChoice] = useState(DELETE_NEITHER);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const uninstall = async () => {
    setBusy(true);
    setFailed(false);
    try {
      if (!keep) await runFullCleanup(choice);
      const started = await post<boolean>("/host", {
        method: "uninstall",
        args: { deleteData: !keep, ...choice },
      });
      if (!started) throw new Error("the uninstaller did not start");
      closeModal?.();
    } catch (e) {
      console.error("[Unifideck] uninstalling failed:", e);
      setFailed(true);
      setBusy(false);
    }
  };

  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <div className="DialogHeader" role="heading" aria-level={1}>
        {t("standalone.uninstallTitle")}
      </div>
      {failed && (
        <div className="DialogBodyText">{t("standalone.uninstallFailed")}</div>
      )}
      <ToggleField
        label={t("standalone.keepData")}
        description={t(
          keep ? "standalone.keepDataOn" : "standalone.keepDataOff",
        )}
        checked={keep}
        disabled={busy}
        onChange={(on) => {
          setKeep(on);
          setChoice(DELETE_NEITHER);
        }}
      />
      {!keep && <CleanupToggles choice={choice} onChange={setChoice} />}
      {/* Cancel first, so the safe choice is where the gamepad lands. */}
      <Focusable
        flow-children="row"
        style={{
          display: "flex",
          gap: 10,
          justifyContent: "flex-end",
          marginTop: 12,
        }}
      >
        <DialogButton disabled={busy} onClick={() => closeModal?.()}>
          {t("common.cancel")}
        </DialogButton>
        <DialogButton disabled={busy} onClick={() => void uninstall()}>
          {t(busy ? "common.working" : "standalone.uninstall")}
        </DialogButton>
      </Focusable>
    </ModalRoot>
  );
};

export function askToUninstall(): void {
  showModal(<UninstallModal />);
}
