/** The Support Us section: one button per link, each opening its own code. */
import { describe, expect, it, vi } from "vitest";

const showModal = vi.hoisted(() => vi.fn());
vi.mock("@decky/ui", () => ({
  DialogButton: "button",
  Focusable: "div",
  ModalRoot: "div",
  showModal,
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
vi.mock("../shared/QamSection", () => ({
  PanelSection: "section",
  PanelSectionRow: "div",
}));

import { SupportQrModal } from "../modals/SupportQrModal";
import { SupportSection } from "./SupportSection";
import { SUPPORT_LINKS } from "./support-links";

interface Node {
  type?: unknown;
  props?: { children?: unknown; onClick?: () => void; d?: string; "aria-label"?: string };
}

function find(node: unknown, type: string): Node[] {
  if (Array.isArray(node)) return node.flatMap((n) => find(n, type));
  if (!node || typeof node !== "object") return [];
  const el = node as Node;
  return [...(el.type === type ? [el] : []), ...find(el.props?.children, type)];
}

describe("SupportSection", () => {
  it("opens the code of the link that was pressed", () => {
    const buttons = find(SupportSection({}), "button");
    expect(buttons.map((b) => b.props?.["aria-label"])).toEqual([
      "Ko-fi",
      "PayPal",
      "GitHub Sponsors",
      "Discord",
    ]);
    buttons.forEach((button, i) => {
      button.props?.onClick?.();
      expect(showModal.mock.lastCall?.[0].props.link).toBe(SUPPORT_LINKS[i]);
    });
  });

  it("draws the link's own code and closes", () => {
    const closeModal = vi.fn();
    for (const link of SUPPORT_LINKS) {
      const modal = SupportQrModal({ link, closeModal });
      expect(find(modal, "path")[0].props?.d).toBe(link.path);
      find(modal, "button")[0].props?.onClick?.();
    }
    expect(closeModal).toHaveBeenCalledTimes(SUPPORT_LINKS.length);
  });
});
