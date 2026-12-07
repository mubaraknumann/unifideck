/**
 * The Easy Anti-Cheat install notice: shown only when the backend says the
 * game needs the host checks, and never a blocker when the status is
 * unreadable (the launch checks again).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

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
    call.mockResolvedValue({ success: true, applies: false });
    expect(await antiCheatStatusFor(fortnite)).toBeNull();
  });

  it("is null when the RPC fails", async () => {
    call.mockRejectedValue(new Error("offline"));
    expect(await antiCheatStatusFor(fortnite)).toBeNull();
  });

  it("carries the host status when it applies", async () => {
    call.mockResolvedValue({
      success: true,
      applies: true,
      eligible: false,
      steamos: true,
      failed: ["steamos", "iommu"],
      missing_kargs: ["intel_iommu=on"],
      guide_url: "https://www.easy.ac/support/articles#linux-setup",
    });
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
    call.mockResolvedValue({ success: true, applies: false });
    expect(await confirmAntiCheatHost(fortnite)).toBe(true);
    expect(showModal).not.toHaveBeenCalled();
  });

  it("resolves with the user's choice when the notice shows", async () => {
    call.mockResolvedValue({
      success: true,
      applies: true,
      eligible: true,
      steamos: false,
      failed: [],
      guide_url: "",
    });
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
