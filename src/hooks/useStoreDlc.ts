/**
 * useStoreDlc: the owned DLC of an Epic or GOG game, loaded with its page.
 *
 * Which stores have a DLC picker is the backend's `has_dlc_picker`
 * capability, never a list here. Asks when the page opens and again when a
 * download of the game ends, so the list and the last pick stay current.
 * The game page's DLC button reads it (`useDlcLink`).
 */
import { useCallback, useEffect, useState } from "react";
import { useEventBus } from "../api/event-bus-client";
import {
  fetchInstallDlc,
  type InstallDlcList,
} from "../services/store/dlc-flow";
import { Events } from "../types/events";
import type { Game } from "../types/api";
import { storeHasCapability } from "./useStoreCapability";

export interface StoreDlcQuery {
  list: InstallDlcList | null;
  refetch: () => Promise<void>;
}

export function useStoreDlc(game: Game | null | undefined): StoreDlcQuery {
  const applies = !!game && storeHasCapability(game.store, "has_dlc_picker");
  const gameId = applies ? game.store_game_id : "";
  const [list, setList] = useState<InstallDlcList | null>(null);
  const refetch = useCallback(async () => {
    if (!game || !applies) {
      setList(null);
      return;
    }
    setList(await fetchInstallDlc(game));
    // `game` changes identity on every render; its id is what matters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [applies, gameId]);
  useEffect(() => {
    void refetch();
  }, [refetch]);
  const onDownloadEnded = useCallback(
    (payload: Record<string, unknown>) => {
      const id = payload.store_game_id ?? payload.game_id;
      if (gameId && id === gameId) void refetch();
    },
    [gameId, refetch],
  );
  useEventBus(Events.DOWNLOAD_COMPLETE, onDownloadEnded, [onDownloadEnded]);
  useEventBus(Events.DOWNLOAD_FAILED, onDownloadEnded, [onDownloadEnded]);
  return { list, refetch };
}
