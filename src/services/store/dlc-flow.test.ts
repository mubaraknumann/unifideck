/**
 * The Epic/GOG install DLC picker: every DLC ticked the first time, the
 * last pick after that, sizes only when the store gives them, and a cancel
 * stops the install.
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

import { chooseInstallDlc, manageInstallDlc } from "./dlc-flow";
import type { Game } from "../../types/api";

const game = { store: "gog", store_game_id: "1", title: "Game" } as Game;

type ModalProps = {
  props: {
    items: { key: string; description?: string }[];
    initial: string[];
    footer?: (t: ReadonlySet<string>) => unknown;
    onConfirm: (s: string[]) => void;
    closeModal: () => void;
  };
};

beforeEach(() => {
  call.mockReset();
  showModal.mockReset();
});

describe("chooseInstallDlc", () => {
  it("goes ahead without a modal when the game has no DLC", async () => {
    call.mockResolvedValue(envelope({ dlc: [], selected: null }));
    expect(await chooseInstallDlc(game)).toBe(true);
    expect(showModal).not.toHaveBeenCalled();
  });

  it("ticks every DLC the first time and saves the pick", async () => {
    call.mockResolvedValueOnce(
      envelope({
        dlc: [
          { id: "10", title: "A", size_bytes: 1_000_000 },
          { id: "11", title: "B", size_bytes: null },
        ],
        selected: null,
      }),
    );
    call.mockResolvedValueOnce(envelope(null));
    showModal.mockImplementation((el: ModalProps) => {
      expect(el.props.initial).toEqual(["10", "11"]);
      expect(el.props.items[0].description).toBeTruthy();
      expect(el.props.footer).toBeDefined();
      queueMicrotask(() => {
        el.props.onConfirm(["10"]);
        el.props.closeModal();
      });
      return { Close: vi.fn() };
    });
    expect(await chooseInstallDlc(game)).toBe(true);
    expect(call).toHaveBeenLastCalledWith("set_install_dlc", "gog", "1", ["10"]);
  });

  it("starts from the last pick, shows no sizes it lacks, and a cancel stops", async () => {
    call.mockResolvedValue(
      envelope({ dlc: [{ id: "A", title: "A", size_bytes: null }], selected: [] }),
    );
    showModal.mockImplementation((el: ModalProps) => {
      expect(el.props.initial).toEqual([]);
      expect(el.props.items[0].description).toBeUndefined();
      expect(el.props.footer).toBeUndefined();
      queueMicrotask(() => el.props.closeModal());
      return { Close: vi.fn() };
    });
    expect(await chooseInstallDlc(game)).toBe(false);
    expect(call).toHaveBeenCalledTimes(1);
  });
});

describe("chooseInstallDlc with the real RPC envelope", () => {
  it("reads the DLC from the envelope's data", async () => {
    call.mockResolvedValueOnce({
      success: true,
      error: null,
      data: { dlc: [{ id: "10", title: "A", size_bytes: null }], selected: null },
    });
    call.mockResolvedValueOnce({ success: true, error: null, data: null });
    showModal.mockImplementation((el: ModalProps) => {
      expect(el.props.initial).toEqual(["10"]);
      queueMicrotask(() => {
        el.props.onConfirm([]);
        el.props.closeModal();
      });
      return { Close: vi.fn() };
    });
    expect(await chooseInstallDlc(game)).toBe(true);
    expect(showModal).toHaveBeenCalledTimes(1);
  });
});

describe("manageInstallDlc (the game page's DLC button)", () => {
  const list = {
    dlc: [
      { id: "10", title: "A", size_bytes: null },
      { id: "11", title: "B", size_bytes: null },
    ],
    selected: null,
  };
  const pick = (ids: string[]) =>
    showModal.mockImplementation((el: ModalProps) => {
      queueMicrotask(() => {
        el.props.onConfirm(ids);
        el.props.closeModal();
      });
      return { Close: vi.fn() };
    });

  it("saves a change and queues an update on an installed game", async () => {
    call.mockResolvedValue(envelope(null));
    pick(["10"]);
    const installed = { ...game, is_installed: true, app_id: 42 } as Game;
    expect(await manageInstallDlc(installed, list)).toBe(true);
    expect(call).toHaveBeenCalledWith("set_install_dlc", "gog", "1", ["10"]);
    expect(call).toHaveBeenLastCalledWith("update_game", 42);
  });

  it("does nothing when the pick did not change", async () => {
    pick(["10", "11"]);
    expect(await manageInstallDlc(game, list)).toBe(false);
    expect(call).not.toHaveBeenCalled();
  });

  it("only saves before the game is installed", async () => {
    call.mockResolvedValue(envelope(null));
    pick([]);
    expect(await manageInstallDlc({ ...game, is_installed: false } as Game, list)).toBe(true);
    expect(call).toHaveBeenCalledTimes(1);
  });
});
