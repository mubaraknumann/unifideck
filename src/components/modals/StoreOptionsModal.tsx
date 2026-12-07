/**
 * StoreOptionsModal — the options for one signed-in store row in
 * Settings → Stores. Sign in / out sits on the row itself.
 *
 * A shell, not a feature: the title row plus whatever the caller hands in
 * as `children` (`StoreOptionsBody`, which reads the sync state itself and
 * so stays live while the modal is open).
 *
 * Callback, not the injected ``closeModal``: Steam's modal manager
 * overwrites that prop (see ``GameVaultConnectModal``). B / Esc /
 * background-dismiss reach ``onCancel``.
 *
 * The row styles travel with the modal: it is its own document, so the
 * stylesheet the row rendered does not reach it.
 */
import { FC, ReactNode } from "react";
import { ModalRoot } from "@decky/ui";
import { STORE_ROW_CSS } from "../settings/storeConnections.css";

interface Props {
  icon: ReactNode;
  title: string;
  onCancel: () => void;
  /** The modal's live contents. */
  children: ReactNode;
}

export const StoreOptionsModal: FC<Props> = ({
  icon,
  title,
  onCancel,
  children,
}) => (
  <ModalRoot onCancel={onCancel}>
    <style>{STORE_ROW_CSS}</style>
    <div className="unifideck-store-modal-title">
      {icon}
      <span className="unifideck-store-row-name">{title}</span>
    </div>
    {children}
  </ModalRoot>
);

export default StoreOptionsModal;
