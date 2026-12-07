/**
 * NativeGameInfoTab: the content of our Game info tab.
 *
 * Steam's `GameInfoContainer` with the about block, the last-session
 * achievement summary, the quick links (Store Page, Community Hub, …, Support) in
 * Steam's own link markup, and Steam's own "Found in these collections".
 * The links are the same list the legacy panel shows (`gameLinks`).
 *
 * `HeaderLatchNudge` keeps Steam's tab header from latching over the play
 * bar when this tab is the one the page opens on.
 */
import { FC } from "react";
import { DialogButton, Focusable } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { useGameInfo } from "../../hooks/useGameInfo";
import { useGameMetadata } from "../../hooks/useGameMetadata";
import {
  cx,
  getNativeClasses,
} from "../../lib/steam-bridge/native-app-details";
import { GameAchievementsSummary } from "../../components/info/GameAchievementsSummary";
import {
  activateLink,
  gameLinks,
} from "../../components/info/GameInfoNavButtons";
import { useDlcLink } from "../../hooks/useDlcLink";
import { NativeGameInfoAbout } from "./NativeGameInfoAbout";
import { HeaderLatchNudge } from "./HeaderLatchNudge";
import { NativeCollections } from "./NativeCollections";
import type { GameMetadata } from "../../types/api";
import { UI } from "../../lib/ui-colors";

interface Props {
  appId: number;
  overview: object;
}

const QuickLinks: FC<{ meta: GameMetadata; dlcAction?: () => void }> = ({
  meta,
  dlcAction,
}) => {
  const { t } = useTranslation();
  const { details, links } = getNativeClasses();
  return (
    <Focusable
      className={details.GameInfoQuickLinks}
      flow-children="row"
      style={{ display: "flex", flexWrap: "wrap", gap: 8 }}
    >
      {gameLinks(meta, dlcAction).map((link) => (
        <Focusable
          key={link.key}
          className={links.Anchor}
          onActivate={() => activateLink(link)}
          onClick={() => activateLink(link)}
        >
          <div className={links.Link}>
            <span className={links.Text}>
              {t(`gameInfoPanel.buttons.${link.labelKey}`)}
            </span>
          </div>
        </Focusable>
      ))}
    </Focusable>
  );
};

/** What the tab shows before (or instead of) the metadata: a loading line,
 *  a failure with Retry, or "no metadata". Never an empty tab. */
const InfoStatus: FC<{
  loading: boolean;
  failed: boolean;
  onRetry: () => void;
}> = ({ loading, failed, onRetry }) => {
  const { t } = useTranslation();
  const { details } = getNativeClasses();
  const text = failed
    ? t("gameInfoPanel.failedToLoadMetadata")
    : loading
    ? t("gameInfoPanel.loading")
    : t("gameInfoPanel.noMetadata");
  return (
    <Focusable
      className={cx(details.GameInfoContainer)}
      flow-children="row"
      style={{ display: "flex", alignItems: "center", gap: 12 }}
    >
      <span role="status" style={{ color: UI.muted, fontSize: 14 }}>
        {text}
      </span>
      {failed && (
        <DialogButton
          style={{ width: "auto", minWidth: 0, flex: "0 0 auto" }}
          onClick={onRetry}
        >
          {t("common.retry")}
        </DialogButton>
      )}
    </Focusable>
  );
};

export const NativeGameInfoTab: FC<Props> = ({ appId, overview }) => {
  const { data: game } = useGameInfo(appId);
  const {
    data: meta,
    loading: metaLoading,
    error: metaError,
    refresh: refreshMeta,
  } = useGameMetadata(appId);
  const dlcAction = useDlcLink(game);
  const ready = !!game && !!meta;

  const { details } = getNativeClasses();
  return (
    <div>
      {!ready && (
        <InfoStatus
          loading={!game || metaLoading}
          failed={metaError != null}
          onRetry={() => void refreshMeta()}
        />
      )}
      {ready && <HeaderLatchNudge />}
      {ready && (
        <Focusable
          className={cx(details.GameInfoContainer)}
          flow-children="column"
        >
          <NativeGameInfoAbout
            appId={appId}
            overview={overview}
            game={game}
            meta={meta}
          />
          <GameAchievementsSummary
            store={game.store}
            gameId={game.id}
            title={game.title}
          />
          <QuickLinks meta={meta} dlcAction={dlcAction} />
          <NativeCollections appId={appId} />
        </Focusable>
      )}
    </div>
  );
};
