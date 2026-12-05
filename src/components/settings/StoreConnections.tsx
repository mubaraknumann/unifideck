/**
 * StoreConnections — per-store login status + Sign-in / Logout action.
 *
 * Rebuilt from staging:`src/components/settings/StoreConnections.tsx`:
 * rich rows with a prominent StoreIcon (green when connected, white
 * when disconnected), the localised display name, and the new
 * `StoreAuthButton` as the action target. Driver hooks (`useStores`,
 * `useStoreAuth`) come from the current architecture so the data
 * plane is unchanged.
 */
import { FC } from "react";
import { DialogButton, Focusable } from "@decky/ui";
import { PanelSection } from "../shared/QamSection";
import { useTranslation } from "react-i18next";
import { useStores } from "../../contexts/StoreContext";
import { useStoreAuth } from "../../hooks/useStoreAuth";
import { hasStorefront } from "../../services/store/StorefrontLauncher";
import { StoreIcon } from "../shared/StoreIcon";
import { StoreAuthButton } from "./StoreAuthButton";
import { StoreStorefrontButton } from "./StoreStorefrontButton";
import { STORE_ROW_CSS } from "./storeConnections.css";
import { AuthDispatcher } from "../../services/auth/AuthDispatcher";
import { usePendingSignIn } from "../../stores/pending-signin-store";
import type { StoreId } from "../../types/api";
import { useAuth } from "../../contexts/AuthContext";
import { StatusRow } from "../shared/StatusRow";
import { UI, TEXT_MIN, TARGET_MIN_QAM } from "../../lib/ui-colors";

const SMALL_BUTTON = {
  padding: "0 10px",
  fontSize: TEXT_MIN,
  height: TARGET_MIN_QAM,
  width: "fit-content",
  minWidth: "unset",
} as const;

/**
 * A sign-in waiting for the user (the Microsoft device-code flow). The code
 * is already filled in on the page in the auth window; it is shown here
 * because the QAM renders above that window, and the window may have been
 * closed. The backend keeps waiting until the code expires either way.
 */
const PendingSignInRow: FC<{ storeId: StoreId }> = ({ storeId }) => {
  const { t } = useTranslation();
  const pending = usePendingSignIn(storeId);
  if (!pending) return null;
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 6,
        padding: "2px 0 4px 26px",
      }}
    >
      <span style={{ fontSize: TEXT_MIN, color: UI.subtle }}>
        {t("auth.microsoft.code")}{" "}
        <bdi
          style={{
            fontFamily: "monospace",
            fontSize: 15,
            fontWeight: 600,
            letterSpacing: "0.05em",
            color: UI.white,
          }}
        >
          {pending.userCode}
        </bdi>
      </span>
      <div style={{ display: "flex", gap: 6, flex: "0 0 auto" }}>
        {!pending.windowOpen && (
          <DialogButton
            style={SMALL_BUTTON}
            onClick={() => void AuthDispatcher.reopenWindow(storeId)}
          >
            {t("auth.microsoft.reopen")}
          </DialogButton>
        )}
        <DialogButton
          style={SMALL_BUTTON}
          onClick={() => void AuthDispatcher.cancel(storeId)}
        >
          {t("common.cancel")}
        </DialogButton>
      </div>
    </div>
  );
};

// ROW_CONFIG lived here: a per-store map of "if the status is
// `legendary_not_installed`, show `storeConnections.legendaryNotInstalled`".
// It could never fire. `StoreStatus` is a closed union of
// "connected" | "disconnected" | "expired" | "error", so the comparison was
// against a value the type cannot hold, and no backend has ever emitted
// either string. It also covered only 2 of the 3 CLI stores — GOG gained a
// CLITool in the §3.2 pass and never got a row.
//
// Telling the user *which* bundled CLI is missing is worth having: a lost
// exec bit is a real failure mode (`scripts/ensure_executable_bits.py`), and
// since §3.5 a missing gogdl makes GOG unavailable. Rebuilding it needs a
// real reason on the status payload, for all three stores — audit register
// item 50. A mechanism that cannot work is worse than none, so this one goes.

const StoreRow: FC<{ storeId: StoreId; displayName: string }> = ({
  storeId,
  displayName,
}) => {
  const { t } = useTranslation();
  const { loading: authLoading } = useAuth();
  const { status, busy, connect, disconnect } = useStoreAuth(storeId);
  const isConnected = status === "connected";
  // Until the first status read lands, a signed-in store would show
  // "Sign in", and pressing it would start a second sign-in.
  const statusKnown = status !== undefined || !authLoading;
  // Expired and error both mean "sign in again", so they share the Sign in
  // button, but they must not look like a store that was never connected.
  const problem =
    status === "expired"
      ? t("storeConnections.expired")
      : status === "error"
      ? t("storeConnections.signInProblem")
      : null;

  return (
    <div>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          flexDirection: "row",
          justifyContent: "space-between",
          padding: 0,
        }}
      >
        <div style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
          <StoreIcon
            store={storeId}
            size="18px"
            color={isConnected ? UI.green : UI.white}
          />
          <span style={{ fontSize: 14 }}>{displayName}</span>
        </div>
        {/* One flex box, so the row keeps exactly two direct children
            and `space-between` still reads as "label left, actions
            right". A third direct child would spread them apart. */}
        <div style={{ display: "flex", gap: 6, flex: "0 0 auto" }}>
          {hasStorefront(storeId) && (
            <StoreStorefrontButton
              store={storeId}
              isConnected={isConnected}
              busy={busy}
            />
          )}
          <StoreAuthButton
            store={storeId}
            status={status ?? "disconnected"}
            busy={busy || !statusKnown}
            onConnect={() => void connect()}
            onDisconnect={() => void disconnect()}
          />
        </div>
      </div>
      {problem && (
        <div
          style={{
            fontSize: TEXT_MIN,
            color: UI.amber,
            padding: "2px 0 4px 26px",
          }}
        >
          {problem}
        </div>
      )}
      <PendingSignInRow storeId={storeId} />
    </div>
  );
};

/**
 * Listed after the storefronts. GameVault is a self-hosted server rather
 * than a store, so it goes last instead of in alphabetical order.
 */
const LISTED_LAST: readonly StoreId[] = ["gamevault"];

export const StoreConnections: FC = () => {
  const { t } = useTranslation();
  const { stores, loading, error, refetch } = useStores();
  if (loading || (error && stores.length === 0)) {
    return (
      <PanelSection title={t("storeConnections.title")}>
        {loading ? (
          <StatusRow kind="loading" />
        ) : (
          <StatusRow
            kind="error"
            label={t("storeConnections.loadFailed")}
            onRetry={() => void refetch()}
          />
        )}
      </PanelSection>
    );
  }
  // Stable sort: the backend's order holds within each group.
  const ordered = [...stores].sort(
    (a, b) =>
      Number(LISTED_LAST.includes(a.name)) -
      Number(LISTED_LAST.includes(b.name)),
  );
  return (
    <PanelSection title={t("storeConnections.title")}>
      {/* Rendered once for the whole section, not per row. */}
      <style>{STORE_ROW_CSS}</style>
      {/* "grid", not "row" and not one Focusable per row: six rows each
          holding two buttons resolve as a 2-D grid. With a nav container
          per row, every vertical step re-enters a fresh container and
          lands on an arbitrary column — so moving down the cart column
          would jump to a sign-out button. Per-row containers stay plain
          divs. Same reasoning as DownloadsTab. */}
      <Focusable
        flow-children="grid"
        style={{ display: "flex", flexDirection: "column", gap: 2 }}
      >
        {ordered.map((s) => (
          <StoreRow
            key={s.name}
            storeId={s.name}
            displayName={s.display_name}
          />
        ))}
      </Focusable>
    </PanelSection>
  );
};
