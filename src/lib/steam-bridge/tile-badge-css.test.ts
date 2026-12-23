// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import {
  BADGE_ATTR,
  LOGOS_ATTR,
  downloadsFocusCss,
  ensureBadgeCss,
  joinedBadgeCss,
  removeBadgeCss,
} from "./tile-badge-css";

afterEach(removeBadgeCss);

describe("joined tile badge CSS", () => {
  it("applies only when both badges share the row", () => {
    for (const rule of joinedBadgeCss("Row", "Icon").split("\n")) {
      if (rule.includes("unifideck-official-badge{")) continue;
      expect(rule).toContain(`.Row:has(> [${BADGE_ATTR}]):has(> .Icon:not([${BADGE_ATTR}]))`);
    }
  });

  it("hides our status icon, never the logos", () => {
    expect(joinedBadgeCss("Row", "Icon")).toContain(`> :not([${LOGOS_ATTR}]){display:none`);
  });

  it("drops our copy of Steam's badge when another one is there", () => {
    expect(joinedBadgeCss("Row", "Icon")).toContain(".unifideck-official-badge{display:none");
  });

  it("is empty, not broken, when a class did not resolve", () => {
    expect(joinedBadgeCss("", "Icon")).toBe("");
    expect(joinedBadgeCss("Row", "")).toBe("");
    expect(downloadsFocusCss("")).toBe(`.gpfocus [${BADGE_ATTR}]{opacity:1 !important}`);
  });

  it("is added once per document and removed with the patch", () => {
    ensureBadgeCss(document, "Row", "Icon");
    ensureBadgeCss(document, "Row", "Icon");
    expect(document.head.querySelectorAll("style")).toHaveLength(1);
    removeBadgeCss();
    expect(document.head.querySelectorAll("style")).toHaveLength(0);
  });
});
