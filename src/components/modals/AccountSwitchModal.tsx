/**
 * AccountSwitchModal — post-Steam-account-change prompt.
 *
 * Shown at plugin startup when the backend detects that the
 * current Steam user differs from the user that owns the
 * existing Unifideck registry/auth tokens. Offers three
 * actions : Migrate, Fresh-Start (clear auths), Skip.
 *
 * Fresh Start signs out of every store, so it is listed last (never
 * where the gamepad lands) and asks again before it runs. B means Skip.
 *
 * Driven by the bootstrap-tasks `checkAccountSwitch` flow.
 */
import { FC } from "react";
import {
  ConfirmModal,
  DialogButton,
  Focusable,
  ModalRoot,
  showModal,
} from "@decky/ui";
import { useTranslation } from "react-i18next";
import { FaExchangeAlt, FaForward, FaTrashAlt } from "react-icons/fa";
import { UI } from "../../lib/ui-colors";

interface Props {
  hasRegistry: boolean;
  hasAuthTokens: boolean;
  onMigrate: () => Promise<void> | void;
  onClearAuths: () => Promise<void> | void;
  onSkip: () => void;
  closeModal: () => void;
}

const optionStyle = {
  display: "flex",
  flexDirection: "column",
  alignItems: "flex-start",
  gap: 2,
  padding: "10px 14px",
  height: "auto",
  width: "100%",
  textAlign: "left",
} as const;

const hintStyle = {
  fontSize: 12,
  color: UI.muted,
  whiteSpace: "normal",
} as const;

const labelStyle = {
  display: "flex",
  alignItems: "center",
  gap: 8,
} as const;

export const AccountSwitchModal: FC<Props> = ({
  hasRegistry,
  hasAuthTokens,
  onMigrate,
  onClearAuths,
  onSkip,
  closeModal,
}) => {
  const { t } = useTranslation();
  const skip = (): void => {
    closeModal();
    onSkip();
  };
  const confirmFreshStart = (): void => {
    closeModal();
    showModal(
      <ConfirmModal
        strTitle={t("accountSwitch.freshStartConfirmTitle")}
        strDescription={t("accountSwitch.freshStartDescription")}
        strOKButtonText={t("accountSwitch.freshStart")}
        strCancelButtonText={t("common.cancel")}
        bDestructiveWarning
        onOK={() => void onClearAuths()}
        onCancel={onSkip}
      />,
    );
  };
  return (
    <ModalRoot onCancel={skip} closeModal={skip}>
      <div style={{ fontSize: 22, fontWeight: 500, marginBottom: 12 }}>
        {t("accountSwitch.title")}
      </div>
      <div
        style={{
          marginBottom: 20,
          color: UI.text,
          fontSize: 14,
          lineHeight: 1.5,
        }}
      >
        {t("accountSwitch.description")}
      </div>
      <Focusable style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {hasRegistry && (
          <DialogButton
            onClick={async () => {
              closeModal();
              await onMigrate();
            }}
            style={optionStyle}
          >
            <span style={labelStyle}>
              <FaExchangeAlt /> {t("accountSwitch.migrate")}
            </span>
            <span style={hintStyle}>
              {t("accountSwitch.migrateDescription")}
            </span>
          </DialogButton>
        )}
        <DialogButton onClick={skip} style={optionStyle}>
          <span style={labelStyle}>
            <FaForward /> {t("accountSwitch.skip")}
          </span>
        </DialogButton>
        {hasAuthTokens && (
          <DialogButton onClick={confirmFreshStart} style={optionStyle}>
            <span style={labelStyle}>
              <FaTrashAlt color={UI.dangerText} />{" "}
              {t("accountSwitch.freshStart")}
            </span>
            <span style={hintStyle}>
              {t("accountSwitch.freshStartDescription")}
            </span>
          </DialogButton>
        )}
      </Focusable>
    </ModalRoot>
  );
};
