/**
 * NativeStoreRow: the game's own store, under Steam's stock Game info.
 *
 * Shown only when Decky Metadata supplies the page (`decky-metadata.ts`).
 * Steam's Game info then describes the matched Steam game, and says nothing
 * about the copy the user owns. This adds just that: which store, its size,
 * the last session's achievements, and the store's page, DLC and support.
 */
import { FC } from "react";
import { Focusable } from "@decky/ui";
import { storeLinks } from "../../components/info/GameInfoNavButtons";
import { GameAchievementsSummary } from "../../components/info/GameAchievementsSummary";
import { StoreIcon } from "../../components/shared/StoreIcon";
import { useDlcLink } from "../../hooks/useDlcLink";
import { useGameInfo } from "../../hooks/useGameInfo";
import { useGameMetadata } from "../../hooks/useGameMetadata";
import { useGameSize } from "../../hooks/useGameSize";
import {
  cx,
  getNativeClasses,
} from "../../lib/steam-bridge/native-app-details";
import { UI } from "../../lib/ui-colors";
import { STORE_VISUALS } from "../../types/store";
import { formatBytes } from "../../utils/format";
import { QuickLinks } from "./NativeGameInfoTab";

export const NativeStoreRow: FC<{ appId: number }> = ({ appId }) => {
  const { data: game } = useGameInfo(appId);
  const { data: meta } = useGameMetadata(appId);
  const dlcAction = useDlcLink(game);
  const measured = useGameSize(appId, Boolean(game?.is_installed));
  if (!game) return null;
  const size = measured ?? game.size_bytes;
  return (
    <Focusable
      className={cx(getNativeClasses().details.GameInfoContainer)}
      flow-children="column"
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 8,
          padding: "8px 0",
          color: UI.text,
          fontSize: 14,
        }}
      >
        <StoreIcon store={game.store} size={16} />
        <span>{STORE_VISUALS[game.store]?.display_name ?? game.store}</span>
        {size != null && size > 0 && (
          <span style={{ color: UI.muted }}>{formatBytes(size)}</span>
        )}
      </div>
      <GameAchievementsSummary
        store={game.store}
        gameId={game.id}
        title={game.title}
      />
      {meta && <QuickLinks items={storeLinks(meta, dlcAction)} />}
    </Focusable>
  );
};
