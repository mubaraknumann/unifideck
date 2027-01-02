import { describe, expect, it, vi } from "vitest";

vi.mock("@decky/ui", () => ({ ErrorBoundary: () => null }));

import { addTab, removeTab, TabButton } from "./quick-access";
import { patchRoute, routeLists } from "./router";
import { findToastTables } from "./toasts";

/* Shapes of Steam's own code and trees. */
/* eslint-disable @typescript-eslint/no-explicit-any */

/** Steam's toast code, cut down, with its real shape. */
function steamToastScope(settings: Record<number, unknown>) {
  const types = new Map<unknown, number>([[2, 19]]);
  const components: Record<string, unknown> = {};
  const code = (text: string) => Object.assign(() => undefined, { toString: () => text });
  const scope = {
    f4: code("function f4(e){let{group:n}=e,i=ze(),a=dNi(e.group.eType);return a}"),
    dNi: code(
      "function dNi(e){switch(e){case 1:return J;default:{let t=w8(e);if(t){if(uki(t))return q;if(lNi[t])return lNi[t]}return null}}}",
    ),
    w8: code("function w8(e){return[...Poa].find(([t,n])=>n==e)[0]}"),
    Yoa: code(
      "function Yoa(e){return e.filter(e=>{let t=C8[e.eType];return!o9.BIsFeatureBlocked(t.eFeature)})}",
    ),
    Poa: types,
    lNi: components,
    C8: settings,
  };
  return { scope, types, components };
}

describe("findToastTables", () => {
  it("finds all three tables from Steam's code", () => {
    const settings = { 1: { eFeature: 0 } };
    const { scope, types, components } = steamToastScope(settings);
    const found = findToastTables(scope, scope.f4);
    expect(found?.types).toBe(types);
    expect(found?.components).toBe(components);
    expect(found?.settings).toBe(settings);
  });

  it("finds nothing when any table is missing, so toasts stay off", () => {
    const { scope } = steamToastScope({ 1: { eFeature: 0 } });
    for (const gone of ["Poa", "lNi", "C8", "Yoa", "w8", "dNi"]) {
      expect(findToastTables({ ...scope, [gone]: undefined }, scope.f4)).toBeNull();
    }
    expect(findToastTables(scope, () => null)).toBeNull();
  });

  it("does not accept a table without Steam's settings in it", () => {
    const { scope } = steamToastScope({ 1: { other: 0 } });
    expect(findToastTables(scope, scope.f4)).toBeNull();
  });
});

const route = (path: string, children: unknown): any => ({
  $$typeof: Symbol.for("react.element"),
  type: "route",
  props: { path, children },
});

describe("patchRoute", () => {
  const page = () => ({ type: "page", props: { n: 1 } });

  it("gives every render the original children, not the patched ones", () => {
    const original = page();
    const r = route("/library", original);
    const seen: unknown[] = [];
    const patch = (props: any) => {
      seen.push(props.children.props.n);
      return { ...props, children: { ...props.children, props: { n: 2 } } };
    };
    patchRoute(r, new Set([patch]));
    patchRoute(r, new Set([patch]));
    expect(seen).toEqual([1, 1]);
    expect(r.props.children.props.n).toBe(2);
    expect(original.props.n).toBe(1);
  });

  it("puts the original back once no patch is left", () => {
    const original = page();
    const r = route("/library", original);
    patchRoute(r, new Set([(p: any) => ({ ...p, children: null })]));
    patchRoute(r, new Set());
    expect(r.props.children).toBe(original);
  });

  it("keeps the page when a patch throws", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const r = route("/library", page());
    patchRoute(
      r,
      new Set([
        () => {
          throw new Error("Steam changed");
        },
      ]),
    );
    expect(r.props.children.props.n).toBe(1);
    expect(error).toHaveBeenCalled();
    error.mockRestore();
  });

  it("leaves unpatched routes alone", () => {
    const original = page();
    const r = route("/store", original);
    patchRoute(r, undefined);
    expect(r.props.children).toBe(original);
  });
});

describe("routeLists", () => {
  it("finds every list of routes, however deep", () => {
    const main = [route("/library", null), route("/store", null)];
    const inGame = [route("/apprunning", null)];
    const tree = {
      props: {
        children: [
          { props: { children: main } },
          { props: { children: { props: { children: inGame } } } },
        ],
      },
    };
    expect(routeLists(tree)).toEqual([main, inGame]);
  });
});

describe("addTab", () => {
  it("adds the tab once and keeps the others", () => {
    const decky = { key: 999, title: "", tab: "", panel: "" };
    const tabs: any[] = [decky];
    const ours = { key: 21828, title: "", tab: "", panel: "" };
    addTab(tabs, ours);
    addTab(tabs, ours);
    expect(tabs.map((t) => t.key)).toEqual([999, 21828]);
  });

  it("is gone from the list afterwards, and only it", () => {
    const tabs: any[] = [{ key: 7 }, { key: 999 }];
    addTab(tabs, { key: 21828, title: "", tab: "", panel: "" });
    removeTab(tabs);
    removeTab(tabs);
    expect(tabs.map((t) => t.key)).toEqual([7, 999]);
  });
});

describe("a menu that stays open", () => {
  it("hides the tab button, and shows it again when Unifideck returns", () => {
    const element = { style: { display: "" } };
    const icon = { closest: () => element } as unknown as HTMLElement;
    const button = new TabButton();
    button.hide();
    button.found(icon);
    button.found(null); // React clears the ref on every redraw
    button.hide();
    expect(element.style.display).toBe("none");
    new TabButton().found(icon);
    expect(element.style.display).toBe("");
  });
});
