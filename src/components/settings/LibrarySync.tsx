/**
 * LibrarySync — sync controls + staging-style progress display.
 *
 * Ported from ``staging:src/components/settings/LibrarySync.tsx``.
 * While a sync is in flight the component shows:
 *  - A progress bar (blue while syncing, amber while downloading artwork)
 *  - After the run, a line naming any store whose sync failed
 *  - The current phase label via i18n (e.g. "Syncing Epic Games…")
 *  - Per-phase X / Y counter lines (games synced, artwork downloaded, metadata extracted)
 *
 * Progress is read from `SyncContext` reactively — the 500ms polling
 * loop inside the provider feeds ``sync.progress``.
 */
import { FC } from "react";
import { ButtonItem, showModal } from "@decky/ui";
import { PanelSection, PanelSectionRow } from "../shared/QamSection";
import { useTranslation } from "react-i18next";
import { FaSync } from "react-icons/fa";
import { useSync } from "../../contexts/SyncContext";
import { useSyncCooldown } from "../../hooks/useSyncCooldown";
import { ForceSyncModal } from "../modals/ForceSyncModal";
import { STORE_VISUALS } from "../../types/store";
import type { StoreId } from "../../types/api";
import { UI, TEXT_MIN } from "../../lib/ui-colors";

// The progress block hides only on terminal statuses (sync not
// running). Allow-listing in-progress phases is fragile because
// the post-sync services (Metadata, Artwork, Compatibility) all
// overwrite ``progress.status`` independently — Compatibility
// sets ``"proton_meta"`` and leaves it there, so the bar would
// stay hidden during artwork download if we required a specific
// in-progress value. Inverting the check makes new phases work
// without needing to add them here.
//
// It also requires ``isSyncing``: once the run has ended, a progress
// snapshot that still names a post-sync phase is stale, and showing it
// left "Checking compatibility data… 1304 / 1305" on screen after a
// finished sync.
const TERMINAL_STATUSES = new Set(["idle", "complete", "error", "cancelled"]);

const SPIN_CSS = `
@keyframes unifideck-sync-spin { to { transform: rotate(360deg); } }
.unifideck-sync-spin { animation: unifideck-sync-spin 1s linear infinite; }
@media (prefers-reduced-motion: reduce) {
  .unifideck-sync-spin { animation: none; }
}
`;

export const LibrarySync: FC = () => {
  const { t } = useTranslation();
  const sync = useSync();
  const cooldown = useSyncCooldown();
  const isSyncing = sync.isSyncing;
  const isCancelling = sync.isCancelling;
  const progress = sync.progress;

  const onForceSync = (): void => {
    showModal(
      <ForceSyncModal
        onResyncArtwork={() => void sync.forceSync(true)}
        onKeepArtwork={() => void sync.forceSync(false)}
        closeModal={() => {}}
      />,
    );
  };

  const isArtwork = progress?.status === "artwork";
  const barColor = isArtwork ? UI.amber : UI.blue;
  const failedNames = sync.failedStores.map(
    (id) => STORE_VISUALS[id as StoreId]?.display_name ?? id,
  );

  return (
    <PanelSection title={t("librarySync.title")}>
      {/* The spin lives here: this section renders in the QAM's own
          document, where the play-section stylesheet is not loaded. */}
      <style>{SPIN_CSS}</style>
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          disabled={isSyncing || !cooldown.canSync}
          onClick={() => void sync.startSync()}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              justifyContent: "center",
            }}
          >
            <FaSync
              className={isSyncing ? "unifideck-sync-spin" : undefined}
              style={{ opacity: cooldown.canSync ? 1 : 0.5 }}
            />
            {isSyncing
              ? t("librarySync.syncing")
              : !cooldown.canSync
              ? t("librarySync.cooldown", { secs: cooldown.remainingSecs })
              : t("librarySync.syncLibraries")}
          </div>
        </ButtonItem>
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          disabled={isSyncing || !cooldown.canSync}
          onClick={onForceSync}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              justifyContent: "center",
            }}
          >
            <FaSync style={{ opacity: cooldown.canSync ? 1 : 0.5 }} />
            {t("librarySync.forceSync")}
          </div>
        </ButtonItem>
      </PanelSectionRow>
      {isSyncing && (
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            onClick={() => void sync.cancelSync()}
            disabled={isCancelling}
          >
            {isCancelling
              ? t("librarySync.cancelling", "Cancelling…")
              : t("librarySync.cancelSync")}
          </ButtonItem>
        </PanelSectionRow>
      )}
      {isSyncing && progress && !TERMINAL_STATUSES.has(progress.status) && (
        <div style={{ fontSize: 12, width: "100%" }}>
          <div style={{ marginBottom: 5, opacity: 0.9 }}>
            {progress.current_game?.label
              ? t(
                  progress.current_game.label,
                  progress.current_game.values ?? {},
                )
              : "…"}
          </div>
          <div
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(progress.progress_percent ?? 0)}
            style={{
              width: "100%",
              height: 4,
              backgroundColor: UI.fillSoft,
              borderRadius: 2,
              overflow: "hidden",
            }}
          >
            <div
              style={{
                width: `${progress.progress_percent ?? 0}%`,
                height: "100%",
                backgroundColor: barColor,
                transition: "width 0.3s ease",
              }}
            />
          </div>
          <div style={{ marginTop: 5, opacity: 0.7 }}>
            {/* Per-counter visibility driven by ``*_total > 0`` so
               each row appears only once its phase has set a real
               denominator. Mirrors staging's progress display where
               steam, unifidb and metacritic each tick independently. */}
            {(progress.total_games ?? 0) > 0 && (
              <div>
                {t("librarySync.gamesSynced", {
                  synced: progress.synced_games ?? 0,
                  total: progress.total_games ?? 0,
                })}
              </div>
            )}
            {(progress.artwork_total ?? 0) > 0 && (
              <div>
                {t("librarySync.artworkDownloaded", {
                  synced: progress.artwork_synced ?? 0,
                  total: progress.artwork_total ?? 0,
                })}
              </div>
            )}
            {(progress.steam_total ?? 0) > 0 && (
              <div>
                {t("librarySync.steamMetadataDownloaded", {
                  synced: progress.steam_synced ?? 0,
                  total: progress.steam_total ?? 0,
                })}
              </div>
            )}
            {(progress.unifidb_total ?? 0) > 0 && (
              <div>
                {t("librarySync.unifidbMetadataDownloaded", {
                  synced: progress.unifidb_synced ?? 0,
                  total: progress.unifidb_total ?? 0,
                })}
              </div>
            )}
            {(progress.metacritic_total ?? 0) > 0 && (
              <div>
                {t("librarySync.metacriticMetadataDownloaded", {
                  synced: progress.metacritic_synced ?? 0,
                  total: progress.metacritic_total ?? 0,
                })}
              </div>
            )}
            {(progress.compat_total ?? 0) > 0 && (
              <div>
                {t("librarySync.compatChecked", {
                  synced: progress.compat_synced ?? 0,
                  total: progress.compat_total ?? 0,
                })}
              </div>
            )}
          </div>
        </div>
      )}
      {/* Kept after the run ends: a store that failed to sync must not look
          like one that synced. The backend error text stays in the log. */}
      {failedNames.length > 0 && (
        <PanelSectionRow>
          <div
            role="status"
            style={{
              fontSize: TEXT_MIN,
              color: UI.amber,
              lineHeight: 1.35,
              padding: "4px 0",
            }}
          >
            {t("librarySync.storesFailed", { stores: failedNames.join(", ") })}
          </div>
        </PanelSectionRow>
      )}
    </PanelSection>
  );
};
