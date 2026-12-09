/**
 * The access of a Microsoft row, read for its tile badge: Game Pass from
 * `metadata.game_pass`, Cloud from the `xcloud` tag, PC from `xbox_pc`.
 */
import { describe, expect, it } from "vitest";
import { readMicrosoftAccess } from "./microsoft-access";

describe("readMicrosoftAccess", () => {
  it("reads a Game Pass title that streams and installs", () => {
    expect(readMicrosoftAccess(["xcloud", "xbox_pc"], { game_pass: true })).toEqual({
      gamePass: true, cloud: true, pc: true,
    });
  });

  it("an owned PC title is not Game Pass", () => {
    expect(readMicrosoftAccess(["xbox_pc"], { game_pass: false })).toEqual({
      gamePass: false, cloud: false, pc: true,
    });
  });

  it("an unknown plan is not claimed as Game Pass", () => {
    expect(readMicrosoftAccess(["xcloud"], {})?.gamePass).toBe(false);
  });

  it("a row with nothing to show gives no badge", () => {
    expect(readMicrosoftAccess([], { game_pass: false })).toBeUndefined();
    expect(readMicrosoftAccess(undefined, undefined)).toBeUndefined();
    expect(readMicrosoftAccess("xcloud", undefined)).toBeUndefined();
  });
});
