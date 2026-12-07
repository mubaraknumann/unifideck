/**
 * StoreAuthButton — compact connect / disconnect button on each
 * `StoreConnections` row, beside the row's options button.
 *
 * Two visual states: disconnected (standard button with the
 * "Sign in" label) and connected (red background with a sign-out
 * icon; hover/focus inverts to white-on-red). The icon-only state
 * carries an aria-label, and pressing it asks before signing out
 * (see useStoreAuth.disconnect).
 *
 * **A button is always rendered.** This used to return null for
 * `"checking"` / `"error"`, which made the whole row blank whenever a
 * backend `STORE_AUTH_FAILED` reached `auth-store` — the status is sticky,
 * so the row lost its only affordance for the rest of the session (and
 * across reloads, via event replay). `wrapper_auth_monitor` states the rule
 * this now enforces: the one answer worse than a button that does nothing is
 * a button that is not there at all. `"error"` and `"expired"` mean "not
 * usably signed in", so they render the disconnected variant — a working
 * Connect button, which is the action that resolves both.
 *
 * (`"checking"` was never in the `StoreStatus` union and could not be
 * reached; it is gone rather than carried forward.)
 *
 * Ported from `staging:src/components/settings/StoreAuthButton.tsx`.
 */
import { FC } from "react";
import { DialogButton } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { FiLogOut } from "react-icons/fi";
import type { StoreId } from "../../types/api";
import { TEXT_MIN, TARGET_MIN_QAM } from "../../lib/ui-colors";

interface Props {
  store: StoreId;
  status: string;
  onConnect: (store: StoreId) => void;
  onDisconnect: (store: StoreId) => void;
  busy?: boolean;
}

export const StoreAuthButton: FC<Props> = ({
  store,
  status,
  onConnect,
  onDisconnect,
  busy,
}) => {
  const { t } = useTranslation();
  const isConnected = status === "connected";
  // Styles live in `storeConnections.css.ts` and are rendered once by
  // `StoreConnections`. They used to be an inline `<style>` here, which
  // meant the same block was parsed once per store row.
  return (
    <>
      <DialogButton
        disabled={busy}
        className={`unifideck-store-auth-button ${
          isConnected ? "connected" : "disconnected"
        }`}
        onClick={() => (isConnected ? onDisconnect(store) : onConnect(store))}
        aria-label={
          isConnected
            ? t("storeConnections.signOut")
            : t("storeConnections.authenticate")
        }
        style={{
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "0 10px",
          fontSize: TEXT_MIN,
          height: TARGET_MIN_QAM,
          width: "fit-content",
          minWidth: TARGET_MIN_QAM,
        }}
      >
        {isConnected ? (
          <FiLogOut size={14} />
        ) : (
          t("storeConnections.authenticate")
        )}
      </DialogButton>
    </>
  );
};
