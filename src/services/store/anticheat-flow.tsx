/**
 * Warn before installing a game that needs an Easy Anti-Cheat Linux v2 host.
 *
 * Fortnite runs under Proton only on a machine Epic's anti-cheat can attest
 * (Secure Boot, kernel lockdown, TPM 2.0, IOMMU, not SteamOS). Which games
 * need it, and what this machine has, are the backend's answer
 * (`get_anticheat_status`, `launcher/anticheat/`), never a list here.
 *
 * Resolves `true` when the install may go ahead: the game needs no check,
 * the status could not be read (the launch still checks), or the user
 * confirmed the notice. `false` when they cancelled.
 */
import { call } from "@decky/api";
import { showModal } from "@decky/ui";
import { rpcRoutes } from "../../api/rpc-routes";
import {
  AntiCheatNoticeModal,
  type AntiCheatHostStatus,
} from "../../components/modals/AntiCheatNoticeModal";
import type { Game, StoreId } from "../../types/api";

interface AntiCheatStatusResponse extends Partial<AntiCheatHostStatus> {
  success: boolean;
  applies?: boolean;
}

/** The host status when `game` needs the checks, else `null`. */
export async function antiCheatStatusFor(
  game: Pick<Game, "store" | "store_game_id">,
): Promise<AntiCheatHostStatus | null> {
  const res = await call<[StoreId, string], AntiCheatStatusResponse>(
    rpcRoutes.getAnticheatStatus,
    game.store,
    game.store_game_id,
  ).catch(() => null);
  if (!res?.success || !res.applies) return null;
  return {
    eligible: res.eligible ?? false,
    steamos: res.steamos ?? false,
    failed: res.failed ?? [],
    missing_kargs: res.missing_kargs ?? [],
    guide_url: res.guide_url ?? "",
  };
}

function openGuide(url: string): void {
  if (url) window.open(`steam://openurl/${url}`, "_blank");
}

/** Show the notice when `game` needs it; see the module docstring. */
export async function confirmAntiCheatHost(game: Game): Promise<boolean> {
  const status = await antiCheatStatusFor(game);
  if (!status) return true;
  return new Promise((resolve) => {
    let confirmed = false;
    const handle = showModal(
      <AntiCheatNoticeModal
        gameTitle={game.title}
        status={status}
        onConfirm={() => {
          confirmed = true;
          resolve(true);
        }}
        onOpenGuide={() => openGuide(status.guide_url)}
        closeModal={() => {
          handle?.Close();
          if (!confirmed) resolve(false);
        }}
      />,
    );
  });
}
