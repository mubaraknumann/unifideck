/**
 * Ask which optional components to install, when a game has any.
 *
 * The options and the last choice are the backend's answer
 * (`get_install_components`); the pick is saved there
 * (`set_install_components`) and the install reads it, as does every later
 * install of the game. Updates keep the components the game was installed
 * with, so they never re-add one the user left out.
 *
 * The base game always installs; each switch adds one optional component.
 * Ticked as the user left them last time, none when never asked.
 *
 * Resolves `true` when the install may go ahead: the game has no optional
 * components, the lookup failed (the install then takes them all, as
 * before), or the user confirmed. `false` when they cancelled.
 */
import { call } from "@decky/api";
import i18n from "i18next";
import { rpcRoutes } from "../../api/rpc-routes";
import { unwrapRpcEnvelope } from "../../api/useRPC";
import type { Game, StoreId } from "../../types/api";
import { pickFromToggleList } from "./toggle-pick";

/** The `data` of `get_install_components` (the RPC envelope is unwrapped). */
interface ComponentsResponse {
  options?: Record<string, string>;
  selected?: string[] | null;
}

/** Ask for and save `game`'s optional components; see the module docstring. */
export async function chooseInstallComponents(game: Game): Promise<boolean> {
  const res = await call<[StoreId, string], unknown>(
    rpcRoutes.getInstallComponents,
    game.store,
    game.store_game_id,
  )
    .then((raw) =>
      unwrapRpcEnvelope<ComponentsResponse | null>(raw, {
        route: rpcRoutes.getInstallComponents,
      }),
    )
    .catch(() => null);
  const options = res?.options ?? {};
  if (Object.keys(options).length === 0) return true;
  const selected = await pickFromToggleList({
    title: i18n.t("componentModal.title"),
    description: i18n.t("componentModal.description", { title: game.title }),
    okText: i18n.t("componentModal.install"),
    items: Object.entries(options).map(([key, label]) => ({ key, label })),
    initial: res?.selected ?? [],
  });
  if (selected == null) return false;
  await call<[StoreId, string, string[]], { success: boolean }>(
    rpcRoutes.setInstallComponents,
    game.store,
    game.store_game_id,
    selected,
  ).catch(() => null);
  return true;
}
