/**
 * The optional-component picker: shown only when a game has components,
 * saves the pick before the install, and never blocks on a failed lookup.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { envelope } from "../../test-support/rpc-envelope";

const call = vi.fn();
const showModal = vi.fn();
vi.mock("@decky/api", () => ({ call: (...a: unknown[]) => call(...a) }));
vi.mock("@decky/ui", () => ({
  showModal: (...a: unknown[]) => showModal(...a),
  ConfirmModal: () => null,
  Focusable: () => null,
  ToggleField: () => null,
}));

import { chooseInstallComponents } from "./component-flow";
import type { Game } from "../../types/api";

const game = { store: "epic", store_game_id: "App", title: "App" } as Game;

type ModalProps = {
  props: {
    initial: string[];
    onConfirm: (s: string[]) => void;
    closeModal: () => void;
  };
};

beforeEach(() => {
  call.mockReset();
  showModal.mockReset();
});

describe("chooseInstallComponents", () => {
  it("goes ahead without a modal when the game has no components", async () => {
    call.mockResolvedValue(envelope({ options: {}, selected: null }));
    expect(await chooseInstallComponents(game)).toBe(true);
    expect(showModal).not.toHaveBeenCalled();
  });

  it("goes ahead when the lookup fails", async () => {
    call.mockRejectedValue(new Error("offline"));
    expect(await chooseInstallComponents(game)).toBe(true);
    expect(showModal).not.toHaveBeenCalled();
  });

  it("opens with the last choice and saves the new one", async () => {
    call.mockResolvedValueOnce(
      envelope({
        options: { high_assets: "High Resolution Assets", mode_b: "Extra Mode" },
        selected: ["mode_b"],
      }),
    );
    call.mockResolvedValueOnce(envelope(null));
    showModal.mockImplementation((el: ModalProps) => {
      expect(el.props.initial).toEqual(["mode_b"]);
      queueMicrotask(() => {
        el.props.onConfirm(["high_assets"]);
        el.props.closeModal();
      });
      return { Close: vi.fn() };
    });
    expect(await chooseInstallComponents(game)).toBe(true);
    expect(call).toHaveBeenLastCalledWith("set_install_components", "epic", "App", ["high_assets"]);
  });

  it("starts with nothing ticked when never asked, and a cancel stops the install", async () => {
    call.mockResolvedValue(
      envelope({ options: { high_assets: "High Resolution Assets" }, selected: null }),
    );
    showModal.mockImplementation((el: ModalProps) => {
      expect(el.props.initial).toEqual([]);
      queueMicrotask(() => el.props.closeModal());
      return { Close: vi.fn() };
    });
    expect(await chooseInstallComponents(game)).toBe(false);
    expect(call).toHaveBeenCalledTimes(1);
  });
});

describe("chooseInstallComponents with the real RPC envelope", () => {
  it("reads the options from the envelope's data", async () => {
    call.mockResolvedValueOnce({
      success: true,
      error: null,
      data: { options: { high_assets: "High Resolution Assets" }, selected: null },
    });
    call.mockResolvedValueOnce({ success: true, error: null, data: null });
    showModal.mockImplementation((el: ModalProps) => {
      queueMicrotask(() => {
        el.props.onConfirm([]);
        el.props.closeModal();
      });
      return { Close: vi.fn() };
    });
    expect(await chooseInstallComponents(game)).toBe(true);
    expect(showModal).toHaveBeenCalledTimes(1);
  });
});
