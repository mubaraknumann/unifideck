/**
 * StoreConnections — one row per store.
 *
 * Each row shows the store's icon (green when signed in, white when not),
 * its localised name, a status slot, the Sign in / Sign out button and,
 * for a signed-in store, a three-dot button. That opens
 * `StoreOptionsModal` with `StoreOptionsBody`: the store's game count and
 * status (live while the modal is open) and its actions: Sync games, Sync
 * images, Replace all images, Open store. Every action closes the modal,
 * so its result shows in the row's status slot. Syncing every store is
 * Library Sync's job, the section below.
 *
 * The status slot is empty unless a sync involves the store: progress,
 * an animated arrow while it waits its turn, "Sync failed", or a brief
 * "Done".
 *
 * A sign-in waiting on the user (the Microsoft device-code flow) shows
 * its code beneath the store's row, without opening the modal.
 *
 * Status comes from the per-store rows the backend reports on
 * `get_sync_progress` (`SyncProgress.stores`, `queued`), read by
 * `useStoreRowState` and worded by `storeStatus.ts`. An expired or failed
 * sign-in takes the status slot instead, so it never looks like a store
 * that was simply never connected.
 *
 * Driver hooks (`useStores`, `useStoreAuth`, `useSync`) come from the
 * current architecture so the data plane is unchanged.
 */
import { FC, ReactNode, useEffect } from "react";
import { DialogButton, Focusable, showModal } from "@decky/ui";
import { PanelSection } from "../shared/QamSection";
import { useTranslation } from "react-i18next";
import { FaEllipsisV, FaSync } from "react-icons/fa";
import { useStores } from "../../contexts/StoreContext";
import { useSync } from "../../contexts/SyncContext";
import { useStoreAuth } from "../../hooks/useStoreAuth";
import { hasStorefront } from "../../services/store/StorefrontLauncher";
import { syncStore } from "../../stores/sync-store";
import { StoreIcon } from "../shared/StoreIcon";
import { StoreOptionsModal } from "../modals/StoreOptionsModal";
import { StoreAuthButton } from "./StoreAuthButton";
import { StoreStorefrontButton } from "./StoreStorefrontButton";
import { StoreOptionsBody } from "./StoreOptionsBody";
import { useStoreRowState } from "./storeRowState";
import { STORE_ROW_CSS } from "./storeConnections.css";
import type { StoreStatusLine } from "./storeStatus";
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

/**
 * Listed after the storefronts. GameVault and RomM are self-hosted
 * libraries rather than stores, so they go last instead of in
 * alphabetical order.
 */
const LISTED_LAST: readonly StoreId[] = ["gamevault", "romm"];

/**
 * The status slot. A queued store gets a turning arrow, labelled for
 * screen readers; everything else is text.
 */
const StatusSlot: FC<{ status: StoreStatusLine }> = ({ status }) => {
  if (status.queued) {
    return (
      <span
        className="unifideck-store-row-status unifideck-store-row-queued"
        role="img"
        aria-label={status.text}
        title={status.text}
      >
        <FaSync size={12} />
      </span>
    );
  }
  return (
    <span
      className={`unifideck-store-row-status${
        status.tone === "error" ? " error" : ""
      }`}
    >
      {status.text}
    </span>
  );
};

/**
 * One row: icon, name, status, the Sign in / Sign out button and the
 * options button. Not focusable itself; its buttons are the targets.
 * `onOptions` is absent for a store with no actions (signed out), and its
 * column stays reserved so every row's buttons line up.
 */
const OptionsRow: FC<{
  icon: ReactNode;
  label: string;
  status: StoreStatusLine;
  auth: ReactNode;
  onOptions?: () => void;
}> = ({ icon, label, status, auth, onOptions }) => {
  const { t } = useTranslation();
  return (
    <div className="unifideck-store-row-header">
      {icon}
      <span className="unifideck-store-row-name">{label}</span>
      <StatusSlot status={status} />
      {auth}
      {onOptions ? (
        <DialogButton
          className="unifideck-store-row-options"
          aria-label={t("storeConnections.options", { store: label })}
          onClick={onOptions}
        >
          <FaEllipsisV size={12} />
        </DialogButton>
      ) : (
        <span className="unifideck-store-row-options-gap" aria-hidden />
      )}
    </div>
  );
};

/**
 * Opens a store's options modal. Every action inside closes it first, so
 * a sign-in's or a confirmation's own modal never stacks on this one.
 */
function openOptions(
  icon: ReactNode,
  title: string,
  body: (close: () => void) => ReactNode,
): void {
  const handle = showModal(
    <StoreOptionsModal
      icon={icon}
      title={title}
      onCancel={() => handle.Close()}
    >
      {body(() => handle.Close())}
    </StoreOptionsModal>,
  );
}

const StoreRow: FC<{ storeId: StoreId; displayName: string }> = ({
  storeId,
  displayName,
}) => {
  const { t } = useTranslation();
  const { loading: authLoading } = useAuth();
  const { status, busy, connect, disconnect } = useStoreAuth(storeId);
  const sync = useSync();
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
  const { line } = useStoreRowState(storeId, isConnected, problem);
  const icon = (
    <StoreIcon
      store={storeId}
      size="18px"
      color={isConnected ? UI.green : UI.white}
    />
  );

  // A signed-out store has no actions besides Sign in, which is on the row.
  const onOptions = (): void =>
    openOptions(icon, displayName, (close) => (
      <StoreOptionsBody
        storeId={storeId}
        displayName={displayName}
        close={close}
        onSyncGames={() => void sync.syncGames([storeId])}
        onSyncImages={(replace) => void sync.syncImages([storeId], { replace })}
        storefront={
          hasStorefront(storeId) && (
            <StoreStorefrontButton
              store={storeId}
              isConnected={isConnected}
              busy={busy}
              onPress={close}
            />
          )
        }
      />
    ));

  return (
    <>
      <OptionsRow
        icon={icon}
        label={displayName}
        status={line}
        auth={
          <StoreAuthButton
            store={storeId}
            status={status ?? "disconnected"}
            busy={busy || !statusKnown}
            onConnect={() => void connect()}
            onDisconnect={() => void disconnect()}
          />
        }
        onOptions={isConnected ? onOptions : undefined}
      />
      <PendingSignInRow storeId={storeId} />
    </>
  );
};

export const StoreConnections: FC = () => {
  const { t } = useTranslation();
  const { stores, loading, error, refetch } = useStores();

  // The status poll only runs while a sync does, so read the queued
  // request once when the panel opens.
  useEffect(() => {
    void syncStore.refresh();
  }, []);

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
      {/* "grid", not "row" and not one Focusable per row: the rows each
          hold two buttons and resolve as a 2-D grid. With a nav container
          per row, every vertical step re-enters a fresh container and
          lands on an arbitrary column. Same reasoning as DownloadsTab. */}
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
