/**
 * How a Microsoft title can be played, for the badge on its library tile.
 *
 * Read from the library row the backend already sends
 * (`get_all_unifideck_games`):
 *  - `metadata.game_pass` — `true` when the account has the title through
 *    Game Pass, `false` when it owns it; absent when unknown. Written by the
 *    Xbox PC and xCloud readers (`stores/microsoft`).
 *  - the `xcloud` tag — xCloud streams it ("Cloud").
 *  - the `xbox_pc` tag — Xodus can install it ("PC").
 *
 * One shortcut stands for both ways to play; Play picks between them
 * (`launcher/xbox_pc/routing.py`). The badge only says which exist.
 */

export interface MicrosoftAccess {
  /** The account has it through Game Pass (not owned). */
  gamePass: boolean;
  /** xCloud streams it. */
  cloud: boolean;
  /** Xodus can install it on this PC. */
  pc: boolean;
}

const XCLOUD_TAG = "xcloud";
const XBOX_PC_TAG = "xbox_pc";
const GAME_PASS_KEY = "game_pass";

/** The access of one Microsoft row, or undefined when it shows nothing. */
export function readMicrosoftAccess(
  tags: unknown,
  metadata: Record<string, unknown> | undefined,
): MicrosoftAccess | undefined {
  const tagSet = new Set(
    Array.isArray(tags) ? tags.filter((t) => typeof t === "string") : [],
  );
  const access: MicrosoftAccess = {
    gamePass: metadata?.[GAME_PASS_KEY] === true,
    cloud: tagSet.has(XCLOUD_TAG),
    pc: tagSet.has(XBOX_PC_TAG),
  };
  return access.gamePass || access.cloud || access.pc ? access : undefined;
}
