/**
 * GameInfoCompatRow — top action row of the game info panel.
 *
 * Renders the compatibility badge for the running device, the Details and
 * Synopsis toggle buttons, the Install / Uninstall / Cancel
 * action button (live progress when downloading), and the
 * comma-dot-separated genre tags underneath.
 *
 * The action button drives:
 *  - install via {@link useInstallFlow} (handles GOG language picker);
 *  - uninstall via {@link useGameActions} + {@link UninstallConfirmModal};
 *  - cancel via {@link useGameActions} + a {@link ConfirmModal} dialog.
 *
 * Live progress comes from the {@link useDownloads} queue snapshot
 * — no per-second polling.
 */
import { FC, useCallback, useMemo } from "react";
import { DialogButton, Focusable, showModal } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { useGameInfo } from "../../hooks/useGameInfo";
import { usePlayActions } from "../../hooks/usePlayActions";
import { useDownloads } from "../../contexts/DownloadContext";
import { SteamBridge } from "../../lib/steam-bridge";
import { GameInfoDetailsModal } from "./GameInfoDetailsModal";
import { CompatBadge, asCategory } from "./CompatBadge";
import { GameAchievementsModal } from "./GameAchievementsModal";
import { useStoreCapability } from "../../hooks/useStoreCapability";
import type { GameMetadata } from "../../types/api";
import { queueRow } from "../../hooks/resolvePlaySection";
import { FaChevronDown, FaChevronUp } from "react-icons/fa";
import { UI } from "../../lib/ui-colors";

interface Props {
  appId: number;
  meta: GameMetadata;
  synopsisOpen: boolean;
  onToggleSynopsis: () => void;
  bridge?: SteamBridge;
}

/** Inline-flex sizing for every DialogButton in the panel.
 *  @decky/ui's DialogButton defaults to ``width: 100%`` (settings-
 *  menu styling) — without ``flex: 0 0 auto`` the buttons stretch
 *  to fill their parent flex line. */
const buttonStyle = {
  padding: "0 12px",
  height: 32,
  fontSize: 13,
  minWidth: 0,
  width: "auto",
  flex: "0 0 auto",
  display: "inline-flex",
  alignItems: "center",
} as const;

const defaultBridge = new SteamBridge();

export const GameInfoCompatRow: FC<Props> = ({
  appId,
  meta,
  synopsisOpen,
  onToggleSynopsis,
  bridge = defaultBridge,
}) => {
  const { t } = useTranslation();
  const { data: game } = useGameInfo(appId);
  const downloads = useDownloads();
  const play = usePlayActions(appId, bridge);
  // Was `game?.store === "gog" || game?.store === "epic"` inline — the exact
  // twin of `_ACHIEVEMENT_STORES` in rpc/mixins/achievements.py with nothing
  // linking them (audit register item 31). Adding a store to one side only
  // was silent in both directions: no button, or a button that raises
  // `achievements_unsupported`.
  const supportsAchievements = useStoreCapability(
    game?.store,
    "supports_achievements",
  );

  // The play section's lookup, which skips finished rows: a stale
  // complete/failed row left in the snapshot used to hide Uninstall here.
  const activeDownload = useMemo(() => {
    if (!game) return null;
    const row = queueRow(downloads.queue, game.id);
    return row && row.store === game.store ? row : null;
  }, [downloads.queue, game]);

  const isDownloading = activeDownload != null;

  const showUninstallConfirm = play.uninstall;

  const onDetails = useCallback(() => {
    showModal(<GameInfoDetailsModal meta={meta} closeModal={() => {}} />);
  }, [meta]);

  const onAchievements = useCallback(() => {
    if (!game) return;
    showModal(
      <GameAchievementsModal
        store={game.store}
        gameId={game.id}
        title={game.title}
        closeModal={() => {}}
      />,
    );
  }, [game]);

  // The compat row only exposes Uninstall — Install / Cancel are
  // already covered by the main play section directly above. Show
  // it only when the game is installed and not mid-(re)download.
  //
  // A third clause used to exclude Microsoft games tagged
  // `not_compatible`. No backend ever emitted that tag — it existed
  // only in this expression (audit §2.8's phantom-vocabulary class),
  // so the clause could never be false and the `as never` cast was
  // there because the tag is absent from `GameTag` too. `is_installed`
  // is the real gate: cloud titles are never installed.
  const showAction = !!game && Boolean(game.is_installed) && !isDownloading;

  const compatTrack = meta.compat_device;
  const compatCategory = asCategory(meta.compat?.[compatTrack]?.category);

  return (
    // "grid" rather than "row" — this Focusable lays out as a COLUMN and its
    // buttons sit in a wrapping inner div, so a single-logical-row hint was
    // never true here. See GameInfoNavButtons for why the container-level
    // scrollIntoView is gone.
    <Focusable
      flow-children="grid"
      style={{
        display: "flex",
        flexDirection: "column",
        gap: 8,
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          gap: 8,
        }}
      >
        <CompatBadge
          category={compatCategory}
          track={compatTrack}
          style={{
            padding: "4px 12px",
            fontWeight: 700,
            letterSpacing: 0.5,
          }}
        />
        <DialogButton
          className="unifideck-nav-button"
          style={buttonStyle}
          onClick={onDetails}
        >
          {t("gameInfoPanel.buttons.details")}
        </DialogButton>
        {meta.description && (
          <DialogButton
            // The open state is a class, not an inline fill, so the focus
            // style can still win while the synopsis is open; the chevron
            // says open/closed without relying on the colour.
            className={`unifideck-nav-button${
              synopsisOpen ? " unifideck-toggle-open" : ""
            }`}
            style={{ ...buttonStyle, gap: 6 }}
            aria-expanded={synopsisOpen}
            onClick={onToggleSynopsis}
          >
            {t("gameInfoPanel.buttons.synopsis")}
            {synopsisOpen ? (
              <FaChevronUp size={10} />
            ) : (
              <FaChevronDown size={10} />
            )}
          </DialogButton>
        )}
        {supportsAchievements && (
          <DialogButton
            className="unifideck-nav-button"
            style={buttonStyle}
            onClick={onAchievements}
          >
            {t("gameInfoPanel.buttons.achievements")}
          </DialogButton>
        )}
        {showAction && (
          <DialogButton
            className="unifideck-nav-button unifideck-install-button uninstall-state"
            style={buttonStyle}
            disabled={play.isWorking}
            onClick={showUninstallConfirm}
          >
            {t("gameInfoPanel.buttons.uninstall")}
          </DialogButton>
        )}
      </div>
      {meta.genres.length > 0 && (
        <div style={{ color: UI.muted, fontSize: 13 }}>
          {meta.genres.join(" • ")}
        </div>
      )}
    </Focusable>
  );
};
