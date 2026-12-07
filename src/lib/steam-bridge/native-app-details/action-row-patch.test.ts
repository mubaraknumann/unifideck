import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./gate", () => ({ isUnifideckAppId: () => true }));

import {
  isActionRow,
  isPlaySection,
  patchActionRowFrom,
  setActionRowDecorator,
  setPlaySectionDecorator,
  unpatchActionRow,
  type ActionRowFiber,
} from "./action-row-patch";
import { resetSurfaceReports, surfaceReports } from "../steam-modules/health";

const g = globalThis as unknown as Record<string, unknown>;
g.window ??= globalThis;

const FWD = Symbol.for("react.forward_ref");

// Render sources read live from Steam CL 11272995 (Vite), 2026-12-02.
const ROW_SRC =
  "function(e,t){return(0,Y.jsxs)(B,{className:Lln,children:[(0,Y.jsxs)(B,{className:zln,children:[(0,Y.jsx)(NG,{bShowStreamingSelector:!0,overview:e.overview,className:Rln})]})]})}";
const SECTION_SRC =
  "function(e,t){let{onNav:n,...r}=e;return(0,Y.jsxs)(B,{className:Iln,onFocusWithin:e=>e&&n(),children:[(0,Y.jsx)(Bhr,{...r,ref:t}),(0,Y.jsx)(zWn,{...r})]})}";
const BUTTON_SRC =
  "function(e,t){let n=yA(),r=HN();return(0,Y.jsx)(PG,{...e,navigator:n,instance:r,ref:t})}";

function fwd(source: string) {
  const render = Object.assign(() => ({ type: "div", props: {} }), {
    toString: () => source,
  });
  return { $$typeof: FWD, render };
}

function fiber(
  type: unknown,
  props: Record<string, unknown> | null,
  ret: ActionRowFiber | null,
): ActionRowFiber {
  return { type, memoizedProps: props, return: ret };
}

const DETAILS = { details: {}, overview: { appid: 3000000001 } };

afterEach(() => {
  unpatchActionRow();
  setActionRowDecorator(null);
  setPlaySectionDecorator(null);
  resetSurfaceReports();
});

describe("play bar matchers (no CSS class names)", () => {
  it("recognises the row and the section on a Vite build", () => {
    expect(isActionRow(fiber(fwd(ROW_SRC), DETAILS, null))).toBe(true);
    expect(isPlaySection(fiber(fwd(SECTION_SRC), DETAILS, null))).toBe(true);
  });

  it("rejects the action button itself and props without details", () => {
    const button = { bShowStreamingSelector: true, overview: {} };
    expect(isActionRow(fiber(fwd(BUTTON_SRC), button, null))).toBe(false);
    expect(isActionRow(fiber(fwd(ROW_SRC), { overview: {} }, null))).toBe(false);
    expect(isPlaySection(fiber(fwd(ROW_SRC), DETAILS, null))).toBe(false);
  });

  it("still matches after a reload left our wrapper on render", () => {
    const type = fwd("function render(props, ref) { /* ours */ }") as Record<string, unknown>;
    type.__unifideckOrig_render = Object.assign(() => null, {
      toString: () => ROW_SRC,
    });
    expect(isActionRow(fiber(type, DETAILS, null))).toBe(true);
  });
});

describe("patchActionRowFrom", () => {
  function tree() {
    const forceUpdate = vi.fn();
    const root = { type: "div", memoizedProps: {}, return: null, stateNode: { forceUpdate } };
    const section = fiber(fwd(SECTION_SRC), DETAILS, root as ActionRowFiber);
    const row = fiber(fwd(ROW_SRC), DETAILS, section);
    const button = fiber(fwd(BUTTON_SRC), { bShowStreamingSelector: true }, row);
    const probe = fiber("span", {}, button);
    const node = { __reactFiber$test: probe } as unknown as Element;
    return { node, row, section, forceUpdate };
  }

  it("patches row and section, re-renders, and reports ok", () => {
    const { node, row, section, forceUpdate } = tree();
    const rowRender = (row.type as { render: unknown }).render;
    const sectionRender = (section.type as { render: unknown }).render;
    setActionRowDecorator((el) => el);
    setPlaySectionDecorator((el) => el);
    expect(patchActionRowFrom(node)).toBe(true);
    expect((row.type as { render: unknown }).render).not.toBe(rowRender);
    expect((section.type as { render: unknown }).render).not.toBe(sectionRender);
    expect(forceUpdate).toHaveBeenCalled();
    expect(surfaceReports()["native-play-bar"]?.state).toBe("ok");
  });

  it("reports off, with the cost, when no row is above the probe", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    setActionRowDecorator((el) => el);
    const lonely = { __reactFiber$x: fiber("span", {}, null) } as unknown as Element;
    expect(patchActionRowFrom(lonely)).toBe(false);
    const report = surfaceReports()["native-play-bar"];
    expect(report?.state).toBe("off");
    expect(String(warn.mock.calls[0]?.[0])).toContain("Uninstall button");
    warn.mockRestore();
  });
});
