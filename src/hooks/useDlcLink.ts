/**
 * useDlcLink: the game page's DLC button.
 *
 * Returns the press action when the account owns DLC for the game, else
 * undefined so the button keeps its Steam store link or stays hidden. With
 * an action the button shows whether or not the game has a Steam store
 * page (`gameLinks`), so the DLC list is always reachable.
 *
 *  - Xbox PC games: `useXboxPcDlc` and the Xbox DLC modal. After a change
 *    the backend's update scan turns Play into Update while a ticked DLC is
 *    not installed.
 *  - Epic and GOG games (`has_dlc_picker`): `useStoreDlc` and the same list
 *    the install flow shows (`manageInstallDlc`). On an installed game a
 *    changed pick queues an update.
 */
import { useCallback } from "react";
import { manageInstallDlc } from "../services/store/dlc-flow";
import { manageXboxPcDlc } from "../services/store/xbox-pc-dlc";
import type { Game } from "../types/api";
import { useStoreDlc } from "./useStoreDlc";
import { useXboxPcDlc } from "./useXboxPcDlc";

export function useDlcLink(
  game: Game | null | undefined,
): (() => void) | undefined {
  const xbox = useXboxPcDlc(game);
  const store = useStoreDlc(game);
  const openXbox = useCallback(() => {
    if (!game || !xbox.list) return;
    void manageXboxPcDlc(game.store_game_id, game.title, xbox.list).then(
      (changed) => {
        if (changed) void xbox.refetch();
      },
    );
  }, [game, xbox]);
  const openStore = useCallback(() => {
    if (!game || !store.list) return;
    void manageInstallDlc(game, store.list).then((changed) => {
      if (changed) void store.refetch();
    });
  }, [game, store]);
  if (xbox.list?.applicable && xbox.list.dlc.length > 0) return openXbox;
  if (store.list && store.list.dlc.length > 0) return openStore;
  return undefined;
}
