/**
 * GameInfoInfoRow — inline info card under the compatibility row.
 *
 * Renders `[StoreIcon] Title · Size · Developer · Publisher ·
 * Released · Metacritic` in one wrap-friendly flex row. Each
 * cell is hidden when its value is empty / null, so a non-Steam
 * shortcut with no enrichment data collapses to just the store
 * icon and title.
 *
 * Cloud-save availability used to live here but moved up to the
 * Play row's `MetaInline` (next to Last Played) — it is an
 * at-a-glance decision input, not reference data.
 */
import { FC } from "react";
import { Focusable } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { StoreIcon } from "../shared/StoreIcon";
import { useGameSize } from "../../hooks/useGameSize";
import type { Game, GameMetadata } from "../../types/api";
import { UI, metacriticColor } from "../../lib/ui-colors";
import { formatBytes } from "../../utils/format";

interface Props {
  appId: number;
  game: Game;
  meta: GameMetadata;
}

const Cell: FC<{ label: string; children: React.ReactNode }> = ({
  label,
  children,
}) => (
  <span
    style={{
      display: "inline-flex",
      alignItems: "center",
      gap: 6,
      fontSize: 13,
    }}
  >
    <strong style={{ color: UI.muted, fontWeight: 600 }}>{label}</strong>
    <span style={{ color: UI.text }}>{children}</span>
  </span>
);

export const GameInfoInfoRow: FC<Props> = ({ appId, game, meta }) => {
  const { t } = useTranslation();
  // Fetched out-of-band so it never blocks the panel; fall back to any
  // size already on the game record. See useGameSize.
  const fetchedSize = useGameSize(appId, Boolean(game.is_installed));
  const sizeBytes =
    fetchedSize && fetchedSize > 0 ? fetchedSize : game.size_bytes;
  const size = sizeBytes ? formatBytes(sizeBytes) : null;
  return (
    <Focusable
      flow-children="row"
      onActivate={() => {}}
      noFocusRing
      className="unifideck-game-info-row"
      style={{
        display: "flex",
        flexWrap: "wrap",
        alignItems: "center",
        gap: 16,
        background: "rgba(0, 0, 0, 0.3)",
        borderRadius: 6,
        padding: "12px 16px",
      }}
      onFocus={(e: React.FocusEvent<HTMLDivElement>) => {
        e.currentTarget.scrollIntoView({
          behavior: "smooth",
          block: "nearest",
        });
      }}
    >
      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
        <StoreIcon store={game.store} size={20} />
        <span style={{ fontWeight: 600, color: UI.text, fontSize: 14 }}>
          {game.title}
        </span>
      </span>
      {size && <Cell label={t("gameInfoPanel.labels.size")}>{size}</Cell>}
      {meta.developer && (
        <Cell label={t("gameInfoPanel.labels.developer")}>
          {meta.developer}
        </Cell>
      )}
      {meta.publisher && (
        <Cell label={t("gameInfoPanel.labels.publisher")}>
          {meta.publisher}
        </Cell>
      )}
      {meta.release_date && (
        <Cell label={t("gameInfoPanel.labels.released")}>
          {meta.release_date}
        </Cell>
      )}
      {meta.metacritic != null && (
        <Cell label={t("gameInfoPanel.labels.metacritic")}>
          <span
            style={{
              padding: "2px 8px",
              borderRadius: 3,
              background: metacriticColor(meta.metacritic),
              color: "#000000",
              fontWeight: 700,
              fontSize: 12,
            }}
          >
            {meta.metacritic}
          </span>
        </Cell>
      )}
    </Focusable>
  );
};
