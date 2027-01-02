/**
 * The Easy Anti-Cheat install notice: shown only when the backend says the
 * game needs the host checks, and never a blocker when the status is
 * unreadable (the launch checks again).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { envelope } from "../../test-support/rpc-envelope";

const call = vi.fn();
const showModal = vi.fn();
vi.mock("@decky/api", () => ({ call: (...a: unknown[]) => call(...a) }));
vi.mock("@decky/ui", () => ({
  showModal: (...a: unknown[]) => showModal(...a),
  ConfirmModal: () => null,
}));

import { antiCheatStatusFor, confirmAntiCheatHost } from "./anticheat-flow";
import type { Game } from "../../types/api";

const fortnite = {
  store: "epic",
  store_game_id: "Fortnite",
  title: "Fortnite",
} as Game;

beforeEach(() => {
  call.mockReset();
  showModal.mockReset();
});

describe("antiCheatStatusFor", () => {
  it("is null for a game the checks do not apply to", async () => {
    call.mockResolvedValue(envelope({ applies: false }));
    expect(await antiCheatStatusFor(fortnite)).toBeNull();
  });

  it("is null when the RPC fails", async () => {
    call.mockRejectedValue(new Error("offline"));
    expect(await antiCheatStatusFor(fortnite)).toBeNull();
  });

  it("carries the host status when it applies", async () => {
    call.mockResolvedValue(
      envelope({
        applies: true,
        eligible: false,
        steamos: true,
        failed: ["steamos", "iommu"],
        missing_kargs: ["intel_iommu=on"],
        guide_url: "https://www.easy.ac/support/articles#linux-setup",
      }),
    );
    expect(await antiCheatStatusFor(fortnite)).toEqual({
      eligible: false,
      steamos: true,
      failed: ["steamos", "iommu"],
      missing_kargs: ["intel_iommu=on"],
      guide_url: "https://www.easy.ac/support/articles#linux-setup",
    });
    expect(call).toHaveBeenCalledWith("get_anticheat_status", "epic", "Fortnite");
  });
});

describe("confirmAntiCheatHost", () => {
  it("goes ahead without a modal when the checks do not apply", async () => {
    call.mockResolvedValue(envelope({ applies: false }));
    expect(await confirmAntiCheatHost(fortnite)).toBe(true);
    expect(showModal).not.toHaveBeenCalled();
  });

  it("resolves with the user's choice when the notice shows", async () => {
    call.mockResolvedValue(
      envelope({ applies: true, eligible: true, steamos: false, failed: [], guide_url: "" }),
    );
    // The user acts after the modal is on screen, never inside showModal.
    showModal.mockImplementation(
      (el: { props: { onConfirm: () => void; closeModal: () => void } }) => {
        queueMicrotask(() => {
          el.props.onConfirm();
          el.props.closeModal();
        });
        return { Close: vi.fn() };
      },
    );
    expect(await confirmAntiCheatHost(fortnite)).toBe(true);

    showModal.mockImplementation((el: { props: { closeModal: () => void } }) => {
      queueMicrotask(() => el.props.closeModal());
      return { Close: vi.fn() };
    });
    expect(await confirmAntiCheatHost(fortnite)).toBe(false);
  });
});

describe("antiCheatStatusFor with the real RPC envelope", () => {
  it("reads the status from the envelope's data", async () => {
    call.mockResolvedValue({
      success: true,
      error: null,
      data: { applies: true, eligible: false, steamos: true, failed: ["steamos"], guide_url: "u" },
    });
    expect(await antiCheatStatusFor(fortnite)).toMatchObject({
      steamos: true,
      failed: ["steamos"],
    });
  });
});

describe("the setup guide button", () => {
  it("opens the guide, closes the notice and stops the install", async () => {
    call.mockResolvedValue(
      envelope({
        applies: true,
        eligible: false,
        steamos: false,
        failed: ["iommu"],
        guide_url: "https://g",
      }),
    );
    const open = vi.fn();
    vi.stubGlobal("window", { open });
    showModal.mockImplementation(
      (el: { props: { onOpenGuide: () => void; closeModal: () => void } }) => {
        queueMicrotask(() => {
          el.props.onOpenGuide();
          el.props.closeModal();
        });
        return { Close: vi.fn() };
      },
    );
    expect(await confirmAntiCheatHost(fortnite)).toBe(false);
    expect(open).toHaveBeenCalledWith("steam://openurl/https://g", "_blank");
    vi.unstubAllGlobals();
  });
});
