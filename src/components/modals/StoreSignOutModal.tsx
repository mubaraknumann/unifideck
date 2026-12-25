/**
 * StoreSignOutModal — asks before signing out of a store.
 *
 * Signing out always removes the store's shortcuts from Steam. When games
 * are installed it also asks whether to keep their files or uninstall them.
 *
 * The title and text carry Steam's own global dialog classes, so they follow
 * Steam's design and custom themes. Written as plain class names because
 * `@decky/ui`'s dialog components are undefined when Decky cannot map them.
 */
import { FC, useState } from "react";
import { DialogButton, Focusable, ModalRoot, ToggleField } from "@decky/ui";
import { useTranslation } from "react-i18next";
import type { SignOutChoice, SignOutInfo } from "../../services/store/sign-out";
import { STORE_ROW_CSS } from "../settings/storeConnections.css";
import { SaveLossWarning } from "./SaveLossWarning";

interface Props {
  storeName: string;
  info: SignOutInfo;
  onConfirm: (choice: SignOutChoice) => void;
  closeModal: () => void;
}

const BUTTON = {
  minWidth: 100,
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  gap: 6,
} as const;

export const StoreSignOutModal: FC<Props> = ({
  storeName,
  info,
  onConfirm,
  closeModal,
}) => {
  const { t } = useTranslation();
  const [deletePrefixes, setDeletePrefixes] = useState(false);
  const hasGames = info.installed_titles.length > 0;
  const confirm = (choice: SignOutChoice): void => {
    closeModal();
    onConfirm(choice);
  };
  const keep = { uninstall: false, deletePrefixes: false };

  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <div className="DialogHeader" role="heading" aria-level={1}>
        {t("storeConnections.signOutTitle", { store: storeName })}
      </div>
      <div className="DialogBodyText">
        <div>{t("storeConnections.signOutBody", { store: storeName })}</div>
        {hasGames && (
          <div>
            {t("storeConnections.signOutInstalled", {
              total: info.installed_titles.length,
              names: info.installed_titles.join(", "),
            })}
          </div>
        )}
        {hasGames && info.prefix_always_deleted && (
          <div>{t("storeConnections.signOutProtonAlways")}</div>
        )}
      </div>
      {hasGames && !info.prefix_always_deleted && (
        <ToggleField
          label={t("storeConnections.signOutDeleteProton")}
          checked={deletePrefixes}
          onChange={setDeletePrefixes}
        />
      )}
      {hasGames && deletePrefixes && (
        <div style={{ marginTop: 12 }}>
          <SaveLossWarning unuploaded={info.unuploaded_saves} />
        </div>
      )}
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
        <DialogButton onClick={closeModal} style={BUTTON}>
          {t("common.cancel")}
        </DialogButton>
        <DialogButton onClick={() => confirm(keep)} style={BUTTON}>
          {t(
            hasGames
              ? "storeConnections.signOutKeep"
              : "storeConnections.signOut",
          )}
        </DialogButton>
        {hasGames && (
          <DialogButton
            onClick={() => confirm({ uninstall: true, deletePrefixes })}
            className="unifideck-store-sign-out-uninstall"
            style={BUTTON}
          >
            {t("storeConnections.signOutUninstall")}
          </DialogButton>
        )}
      </Focusable>
      {/* Last: Steam adds a top margin to a header that is not first. */}
      <style>{STORE_ROW_CSS}</style>
    </ModalRoot>
  );
};
