/**
 * Asks once whether to delete the Unifideck Decky plugin, after every shortcut runs
 * the Unifideck app's launcher (`unifideck_host/handover.py`).
 *
 * Keeping it is the first button and what Back means. Only the plugin's code
 * is ever deleted.
 */
import { FC, useState } from "react";
import { DialogButton, Focusable, ModalRoot, showModal } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { post } from "./host";

const PLUGIN_CHANGED = "unifideck-plugin-deleted";

interface Props {
  closeModal?: () => void;
}

export const DeletePluginModal: FC<Props> = ({ closeModal }) => {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const remove = async () => {
    setBusy(true);
    setFailed(false);
    const gone = await post<boolean>("/host", {
      method: "delete_plugin",
    }).catch((e) => {
      console.error("[Unifideck] deleting the plugin failed:", e);
      return false;
    });
    setBusy(false);
    setFailed(!gone);
    if (!gone) return;
    window.dispatchEvent(new CustomEvent(PLUGIN_CHANGED));
    closeModal?.();
  };
  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <div className="DialogHeader" role="heading" aria-level={1}>
        {t("standalone.deleteTitle")}
      </div>
      <div className="DialogBodyText">
        {t(failed ? "standalone.deleteFailed" : "standalone.deleteBody")}
      </div>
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
          {t("standalone.keepPlugin")}
        </DialogButton>
        <DialogButton disabled={busy} onClick={() => void remove()}>
          {t(busy ? "common.working" : "standalone.deletePlugin")}
        </DialogButton>
      </Focusable>
    </ModalRoot>
  );
};

export function askAboutPlugin(): void {
  showModal(<DeletePluginModal />);
}

export async function canDeletePlugin(): Promise<boolean> {
  return post<boolean>("/host", { method: "can_delete_plugin" }).catch(
    () => false,
  );
}

/** Calls back once the plugin is gone. Returns the way to stop. */
export function onPluginDeleted(done: () => void): () => void {
  window.addEventListener(PLUGIN_CHANGED, done);
  return () => window.removeEventListener(PLUGIN_CHANGED, done);
}
