/** The cleanup dialog: saves can only be deleted together with the games. */
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  choice: { deleteGames: false, deleteSaves: false },
  set: vi.fn(),
}));
vi.mock("react", async (original) => ({
  ...(await original<typeof import("react")>()),
  useState: () => [state.choice, state.set],
}));
vi.mock("@decky/ui", () => ({ ConfirmModal: "modal", ToggleField: "toggle" }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
vi.mock("./SaveLossWarning", () => ({ SaveLossWarning: "warning" }));

import { CleanupConfirmModal } from "./CleanupConfirmModal";

interface Node {
  type?: unknown;
  props?: {
    children?: unknown;
    onChange?: (on: boolean) => void;
    onOK?: () => void;
  };
}

function find(node: unknown, type: string): Node[] {
  if (Array.isArray(node)) return node.flatMap((n) => find(n, type));
  if (!node || typeof node !== "object") return [];
  const el = node as Node;
  if (typeof el.type === "function") return find(el.type(el.props), type);
  return [...(el.type === type ? [el] : []), ...find(el.props?.children, type)];
}

const onConfirm = vi.fn();
const render = (deleteGames: boolean, deleteSaves = false): unknown => {
  state.choice = { deleteGames, deleteSaves };
  return CleanupConfirmModal({ onConfirm });
};

beforeEach(() => {
  state.set.mockReset();
  onConfirm.mockReset();
});

describe("CleanupConfirmModal", () => {
  it("offers the saves toggle only once the games go", () => {
    expect(find(render(false), "toggle")).toHaveLength(1);
    expect(find(render(true), "toggle")).toHaveLength(2);
  });

  it("drops the saves choice when the games are kept after all", () => {
    find(render(true, true), "toggle")[0]?.props?.onChange?.(false);
    expect(state.set).toHaveBeenCalledWith({
      deleteGames: false,
      deleteSaves: false,
    });
  });

  it("warns before deleting saves and passes the choice on", () => {
    expect(find(render(true), "warning")).toHaveLength(0);
    const tree = render(true, true);
    expect(find(tree, "warning")).toHaveLength(1);
    find(tree, "modal")[0]?.props?.onOK?.();
    expect(onConfirm).toHaveBeenCalledWith({
      deleteGames: true,
      deleteSaves: true,
    });
  });
});
