/**
 * The claim gate's two predicates (which games open the claim page, which
 * `install_game` errors mean "claim it first"), and the claim flow reading
 * the real `{success, error, data}` RPC envelope.
 */
import { describe, expect, it, vi } from "vitest";

vi.mock("@decky/api", () => ({ call: vi.fn() }));
vi.mock("@decky/ui", () => ({ showModal: vi.fn(), ConfirmModal: () => null }));
vi.mock("../../lib/steam-bridge/shortcut-types", () => ({
  watchAppStopped: (_appId: number, cb: () => void) => {
    queueMicrotask(cb);
    return () => {};
  },
}));
vi.mock("./StorefrontLauncher", () => ({
  BROWSER_MISSING: "edge_not_installed",
  openStorefrontWindow: vi.fn(),
}));

import { isClaimRequiredError, needsClaim } from "./claim-flow";

describe("needsClaim", () => {
  it("is true only for a game tagged claim_required", () => {
    expect(needsClaim({ store_tags: ["claim_required"] })).toBe(true);
    expect(needsClaim({ store_tags: ["browser"] })).toBe(false);
    expect(needsClaim({})).toBe(false);
  });
});

describe("isClaimRequiredError", () => {
  it.each([
    ["itch_claim_required: claim this game from its bundle on itch.io first", true],
    ["itch_claim_required", true],
    ["itch_no_installable_upload: no Linux or Windows build", false],
    ["claim_required_elsewhere", false],
    [undefined, false],
  ])("%s → %s", (error, expected) => {
    expect(isClaimRequiredError(error)).toBe(expected);
  });
});

describe("claimBeforeInstall with the real RPC envelope", () => {
  it("reads `claimed` from the envelope's data", async () => {
    const { call } = await import("@decky/api");
    const { showModal } = await import("@decky/ui");
    const launcher = await import("./StorefrontLauncher");
    const { envelope } = await import("../../test-support/rpc-envelope");
    const mockedCall = vi.mocked(call);
    mockedCall
      .mockResolvedValueOnce(envelope({ url: "u", bundle_title: "Bundle" }))
      .mockResolvedValueOnce(envelope({ url: "u", bundle_title: "Bundle" }))
      .mockResolvedValueOnce(envelope({ claimed: true }));
    vi.mocked(showModal).mockImplementation((el) => {
      const props = (el as { props: { onConfirm: () => void } }).props;
      queueMicrotask(() => props.onConfirm());
      return { Close: vi.fn() } as never;
    });
    vi.mocked(launcher.openStorefrontWindow).mockResolvedValue({
      success: true,
      app_id: 7,
    } as never);
    const { claimBeforeInstall } = await import("./claim-flow");
    const game = { store: "itch", store_game_id: "1", title: "G" } as never;
    expect(await claimBeforeInstall(game)).toEqual({ success: true });
  });
});
