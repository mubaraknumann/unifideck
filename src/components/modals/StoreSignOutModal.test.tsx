/** The sign-out dialog: which buttons it offers and what each one answers. */
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ deletePrefixes: false }));
vi.mock("react", async (original) => ({
  ...(await original<typeof import("react")>()),
  useState: () => [state.deletePrefixes, vi.fn()],
}));
vi.mock("@decky/ui", () => ({
  DialogButton: "button",
  Focusable: "div",
  ModalRoot: "div",
  ToggleField: "toggle",
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, vars?: { total?: number; names?: string }) =>
      vars?.names ? `${vars.total} (${vars.names})` : key,
  }),
}));
vi.mock("./SaveLossWarning", () => ({ SaveLossWarning: "warning" }));

import { StoreSignOutModal } from "./StoreSignOutModal";

interface Node {
  type?: unknown;
  props?: { children?: unknown; onClick?: () => void };
}

function find(node: unknown, type: string): Node[] {
  if (Array.isArray(node)) return node.flatMap((n) => find(n, type));
  if (!node || typeof node !== "object") return [];
  const el = node as Node;
  return [...(el.type === type ? [el] : []), ...find(el.props?.children, type)];
}

const onConfirm = vi.fn();
const closeModal = vi.fn();

function render(installed: number, always = false): unknown {
  return StoreSignOutModal({
    storeName: "Epic",
    info: {
      installed_titles: Array.from({ length: installed }, (_, i) => `G${i}`),
      prefix_always_deleted: always,
      unuploaded_saves: 0,
    },
    onConfirm,
    closeModal,
  });
}

beforeEach(() => {
  state.deletePrefixes = false;
  onConfirm.mockReset();
  closeModal.mockReset();
});

describe("StoreSignOutModal", () => {
  it("offers only cancel and sign out with nothing installed", () => {
    const tree = render(0);
    const buttons = find(tree, "button");
    expect(buttons).toHaveLength(2);
    expect(find(tree, "toggle")).toHaveLength(0);
    buttons[0]?.props?.onClick?.();
    expect(onConfirm).not.toHaveBeenCalled();
    buttons[1]?.props?.onClick?.();
    expect(onConfirm).toHaveBeenCalledWith({
      uninstall: false,
      deletePrefixes: false,
    });
  });

  it("names the installed games next to their count", () => {
    const text = find(render(2), "div").map((n) => n.props?.children);
    expect(text).toContain("2 (G0, G1)");
  });

  it("never deletes prefixes when the games are kept", () => {
    state.deletePrefixes = true;
    const [, keep, uninstall] = find(render(2), "button");
    keep?.props?.onClick?.();
    expect(onConfirm).toHaveBeenLastCalledWith({
      uninstall: false,
      deletePrefixes: false,
    });
    uninstall?.props?.onClick?.();
    expect(onConfirm).toHaveBeenLastCalledWith({
      uninstall: true,
      deletePrefixes: true,
    });
  });

  it("warns about saves only once the toggle is on", () => {
    expect(find(render(1), "warning")).toHaveLength(0);
    state.deletePrefixes = true;
    expect(find(render(1), "warning")).toHaveLength(1);
  });

  it("has no toggle when uninstalling always deletes the prefix", () => {
    expect(find(render(1), "toggle")).toHaveLength(1);
    expect(find(render(1, true), "toggle")).toHaveLength(0);
  });
});
