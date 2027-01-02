/**
 * The DLC picker for Epic and GOG games, in two places:
 *
 *  - {@link chooseInstallDlc}: the install flow, before the storage picker,
 *    when the game has owned DLC.
 *  - {@link manageInstallDlc}: the game page's DLC button, the same list.
 *    Before install the pick is only saved. On an installed game a changed
 *    pick also queues an update, which installs the DLC that were added.
 *
 * The owned DLC and the last choice are the backend's answer
 * (`get_install_dlc`); the pick is saved there (`set_install_dlc`) and
 * every install, repair and update of the game reads it, so an update never
 * adds a DLC the user left out. Every DLC is ticked the first time, which is
 * what the install took before the picker existed.
 */
import { call } from "@decky/api";
import i18n from "i18next";
import { rpcRoutes } from "../../api/rpc-routes";
import { unwrapRpcEnvelope } from "../../api/useRPC";
import type { Game, StoreId } from "../../types/api";
import { formatDecimalSize } from "../../utils/format";
import { pickFromToggleList } from "./toggle-pick";

export interface InstallDlc {
  id: string;
  title: string;
  size_bytes: number | null;
}

/** The `data` of `get_install_dlc` (the RPC envelope is unwrapped). */
export interface InstallDlcList {
  dlc: InstallDlc[];
  selected: string[] | null;
}

type DlcGame = Pick<Game, "store" | "store_game_id" | "title">;

/** The owned DLC of `game` and the last pick; empty when the lookup fails. */
export async function fetchInstallDlc(game: DlcGame): Promise<InstallDlcList> {
  const res = await call<[StoreId, string], unknown>(
    rpcRoutes.getInstallDlc,
    game.store,
    game.store_game_id,
  )
    .then((raw) =>
      unwrapRpcEnvelope<Partial<InstallDlcList> | null>(raw, {
        route: rpcRoutes.getInstallDlc,
      }),
    )
    .catch(() => null);
  return { dlc: res?.dlc ?? [], selected: res?.selected ?? null };
}

/** The ticked DLC when the picker opens: the last pick, or all of them. */
function initialPick(list: InstallDlcList): string[] {
  return list.selected ?? list.dlc.map((d) => d.id);
}

function openPicker(
  list: InstallDlcList,
  description: string,
  okText: string,
): Promise<string[] | null> {
  const { dlc } = list;
  const sized = dlc.some((d) => d.size_bytes != null);
  return pickFromToggleList({
    title: i18n.t("installDlcModal.title"),
    description,
    okText,
    items: dlc.map((d) => ({
      key: d.id,
      label: d.title,
      description: sized
        ? d.size_bytes != null
          ? formatDecimalSize(d.size_bytes)
          : i18n.t("dlcModal.sizeUnknown")
        : undefined,
    })),
    initial: initialPick(list),
    footer: sized
      ? (ticked) =>
          i18n.t("dlcModal.total", {
            size: formatDecimalSize(
              dlc
                .filter((d) => ticked.has(d.id))
                .reduce((sum, d) => sum + (d.size_bytes ?? 0), 0),
            ),
          })
      : undefined,
  });
}

async function savePick(game: DlcGame, selected: string[]): Promise<void> {
  await call<[StoreId, string, string[]], unknown>(
    rpcRoutes.setInstallDlc,
    game.store,
    game.store_game_id,
    selected,
  ).catch(() => null);
}

/**
 * The install flow's DLC step. Resolves `true` when the install may go
 * ahead: the game has no DLC, the lookup failed (the install then takes
 * every DLC, as before), or the user confirmed. `false` when they cancelled.
 */
export async function chooseInstallDlc(game: Game): Promise<boolean> {
  const list = await fetchInstallDlc(game);
  if (list.dlc.length === 0) return true;
  const selected = await openPicker(
    list,
    i18n.t("installDlcModal.description", { title: game.title }),
    i18n.t("installDlcModal.install"),
  );
  if (selected == null) return false;
  await savePick(game, selected);
  return true;
}

function samePick(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((id) => b.includes(id));
}

/**
 * The game page's DLC button. Resolves `true` when a changed pick was
 * saved. On an installed game the change also queues an update.
 */
export async function manageInstallDlc(
  game: Game,
  list: InstallDlcList,
): Promise<boolean> {
  const installed = game.installed ?? game.is_installed;
  const selected = await openPicker(
    list,
    i18n.t(
      installed ? "installDlcModal.installed" : "installDlcModal.description",
      { title: game.title },
    ),
    i18n.t("dlcModal.save"),
  );
  if (selected == null || samePick(selected, initialPick(list))) return false;
  await savePick(game, selected);
  if (installed && game.app_id) {
    await call<[number], unknown>(rpcRoutes.updateGame, game.app_id).catch(
      () => null,
    );
  }
  return true;
}
