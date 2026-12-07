import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { hasNeedle, hasNeedles, referencesName } from "./needles";
import { componentsRenderedWith, jsxCalls, objectKeysAt } from "./jsx-calls";
import { isClassMapObject, isMemo, ownSource, REACT_FORWARD_REF, REACT_MEMO } from "./shapes";
import * as vite from "./vite-backend";
import { resetWebpackRequire } from "./webpack-backend";
import { findClassMap, findExportInModule, getBackend, ourClassTable } from "./index";
import { reportSurface, resetSurfaceReports, surfaceReports } from "./health";

const g = globalThis as unknown as Record<string, unknown>;
g.window ??= globalThis;
const w = g.window as Record<string, unknown>;

// Real minified call sites, read live from Steam CL 11272995 (2026-12-02).
const APP_DETAILS_TABS =
  "function zhr(e){let{fnOnCancelFromTabHeader:t,...n}=e,r=Ahr(n),i=e.details.unAppID,{onShowTab:a,strActiveTab:o}=zta((0,q.useCallback)((e,t)=>Z.GamepadUI.App.Tab(t,e),[]),{context:i});return(0,Y.jsx)(B6,{canBeHeaderBackground:`on-outer-scroll`,tabs:r,activeTab:o,onShowTab:a,onCancelFromTabHeader:t})}";
const COLLECTIONS =
  'function Ghr(e){let t=E7.GetCollectionListForAppID(e.details.unAppID),n=t.map(e=>(0,Y.jsx)(LB,{children:(0,Y.jsx)(ZJ,{bStartFocused:!1,collection:e,eCoverSize:2,bNoFooterFilter:!0})},e.id)),r=Tan(),o=q.useId();return(0,Y.jsx)(_V,{"aria-labelledby":o,...bhr,scaleGridItems:1,renderOutsideRows:2,scrollElement:r.Element,childElements:n,name:`GameInfo Collections`})}';

function setDfl(scopes: Record<string, Record<string, unknown>>): void {
  w.DFLModules = {
    moduleScopes: new Map(Object.entries(scopes)),
    modules: new Map(),
  };
  vite.resetViteIndex();
}

function memoOf(type: (...a: unknown[]) => unknown) {
  return { $$typeof: REACT_MEMO, type };
}

function fnWithSource<T extends (...a: unknown[]) => unknown>(
  source: string,
  impl?: T,
): (...a: unknown[]) => unknown {
  const f = impl ?? (() => null);
  return Object.assign(f, { toString: () => source });
}

beforeEach(() => {
  delete w.webpackChunksteamui;
  delete w.DFLModules;
  delete w.DFL;
  delete w.CLSTAMP;
  resetWebpackRequire();
  vite.resetViteIndex();
  resetSurfaceReports();
});

afterEach(() => vi.restoreAllMocks());

describe("needles", () => {
  it("matches any quote style for a quoted needle", () => {
    const needle = 'role:"gridcell"';
    expect(hasNeedle('{role:"gridcell"}', needle)).toBe(true);
    expect(hasNeedle("{role:`gridcell`}", needle)).toBe(true);
    expect(hasNeedle("{role:'gridcell'}", needle)).toBe(true);
    expect(hasNeedle("{role:`grid`}", needle)).toBe(false);
  });

  it("requires every needle", () => {
    expect(hasNeedles("a b c", ["a", "c"])).toBe(true);
    expect(hasNeedles("a b c", ["a", "d"])).toBe(false);
  });

  it("references a name only as a whole identifier", () => {
    expect(referencesName("jsx(PG,{})", "PG")).toBe(true);
    expect(referencesName("jsx(PGx,{})", "PG")).toBe(false);
    expect(referencesName("a.PG", "PG")).toBe(false);
    expect(referencesName("x=$PG", "PG")).toBe(false);
    expect(referencesName("f($a)", "$a")).toBe(true);
  });
});

describe("jsx call sites", () => {
  it("reads top-level props, skipping spreads and nested objects", () => {
    const src = "(0,Y.jsx)(X,{a:1,b:{c:2},...e,d,`e`:`x}`})";
    const open = src.indexOf("{");
    expect(objectKeysAt(src, open)).toEqual(["a", "b", "d", "e"]);
  });

  it("finds App-Details' tabbed page by its props", () => {
    expect(componentsRenderedWith(APP_DETAILS_TABS, ["tabs", "activeTab", "onShowTab"])).toEqual([
      "B6",
    ]);
  });

  it("lists every call of Steam's collections renderer", () => {
    expect(jsxCalls(COLLECTIONS).map((c) => c.component)).toEqual(["LB", "ZJ", "_V"]);
    expect(componentsRenderedWith(COLLECTIONS, ["collection", "bNoFooterFilter"])).toEqual(["ZJ"]);
    expect(componentsRenderedWith(COLLECTIONS, ["scaleGridItems", "childElements"])).toEqual([
      "_V",
    ]);
  });
});

describe("own source", () => {
  it("reads a memo's inner type and a forwardRef's render", () => {
    const inner = fnWithSource("function(e){return We(e)}");
    expect(ownSource(memoOf(inner))).toContain("We(e)");
    const ref = { $$typeof: REACT_FORWARD_REF, render: fnWithSource("RENDER") };
    expect(ownSource(ref)).toBe("RENDER");
  });

  it("includes a class's prototype methods, not its constructor twice", () => {
    class Menu {
      render() {
        return "launchSource AppProperties";
      }
    }
    const s = ownSource(Menu);
    expect(s).toContain("launchSource");
    expect(s.match(/class Menu/g)?.length).toBe(1);
  });

  it("reads an instance through its class", () => {
    class Store {
      GetLogoImagesForAppId() {
        return "GetCustomLogoImageURLs";
      }
    }
    expect(ownSource(new Store())).toContain("GetCustomLogoImageURLs");
    expect(ownSource({ plain: 1 })).toBe("");
  });

  it("recognises class maps as plain string-only objects", () => {
    expect(isClassMapObject({ A: "x-", B: "y-" })).toBe(true);
    expect(isClassMapObject({ A: "x-", B: 1 })).toBe(false);
    expect(isClassMapObject({})).toBe(false);
    const getter = Object.defineProperty({}, "A", { get: () => "x", enumerable: true });
    expect(isClassMapObject(getter)).toBe(false);
  });
});

describe("vite backend", () => {
  it("selects vite only when Decky scopes exist and webpack does not", () => {
    expect(getBackend()).toBeNull();
    setDfl({ "chunk~a.js?contenthash=1": { x: () => 1 } });
    expect(getBackend()).toBe("vite");
  });

  it("finds an observer memo by how Steam renders it", () => {
    const B6 = memoOf(fnWithSource("function(e,t){return We(function(){return r(e,t)},i)}"));
    const Mta = fnWithSource("function Mta(e){let{activeTab:r,tabs:i,onShowTab:a}=e}");
    setDfl({
      "chunk~5ad.js?contenthash=x": {
        B6,
        Mta,
        zhr: fnWithSource(APP_DETAILS_TABS),
        other: fnWithSource("(0,Y.jsx)(Mta,{tabs:i,activeTab:r,onShowTab:a})"),
      },
    });
    const hits = vite.renderedWith(["tabs", "activeTab", "onShowTab"], {
      pick: isMemo,
      callerNeedles: ["GamepadUI.App.Tab"],
    });
    expect(vite.only(hits)?.value).toBe(B6);
  });

  it("relates two values of one chunk by runtime names", () => {
    class PG {
      render() {
        return "bShowStreamingSelector ShowStreamingMenu strGameActionDetailsOverride";
      }
    }
    const NG = {
      $$typeof: REACT_FORWARD_REF,
      render: fnWithSource("function(e,t){return(0,Y.jsx)(PG,{...e,ref:t})}"),
    };
    setDfl({ "chunk~5ad.js": { PG, NG }, "chunk~6b.js": { PG: class {} } });
    const cls = vite.only(vite.findBySource(["bShowStreamingSelector"]));
    expect(cls?.name).toBe("PG");
    const refs = vite.referencing(cls!.unit, cls!.name);
    expect(refs.map((r) => r.value)).toEqual([NG]);
  });

  it("matches findExportInModule against each candidate's own source", () => {
    const AppImage = fnWithSource("Either rgSources or app must be specified");
    setDfl({ "chunk~1.js": { i7: AppImage, noise: () => 0 } });
    expect(
      findExportInModule(
        ["Either rgSources or app must be specified"],
        (v): v is unknown => typeof v === "function",
      ),
    ).toBe(AppImage);
  });

  it("adds a lazily loaded chunk's scope through Decky's resolver", async () => {
    setDfl({ "chunk~main.js": {} });
    const scopes = new Map<number, { object: Record<string, unknown> }>();
    const scopedObjects = new Map<number, unknown>();
    w._deckyModuleResolverInternals = { scopes, scopedObjects };
    const late = fnWithSource("late component");
    w.DeckyBackend = {
      call: vi.fn(async (_route: string, id: number) => {
        scopes.set(id, { object: { Late: late } });
      }),
    };
    expect(await vite.addScopeOf(() => 1, "chunk~lazy.js")).toBe(true);
    expect(vite.lookupName("chunk~lazy.js", "Late")).toBe(late);
    expect(scopes.size).toBe(0);
    expect(scopedObjects.size).toBe(0);
  });
});

describe("webpack backend", () => {
  function setWebpack(modules: Record<string, () => Record<string, unknown>>) {
    const factories: Record<string, unknown> = {};
    for (const [id, mod] of Object.entries(modules)) {
      factories[id] = Object.assign(() => undefined, {
        toString: () => `factory ${JSON.stringify(Object.keys(mod()))} ${id}`,
      });
    }
    const req = Object.assign((id: string) => modules[id](), { m: factories });
    const chunks: unknown[] = [];
    chunks.push = ((chunk: [unknown, unknown, (r: unknown) => void]) => {
      chunk[2](req);
      return 0;
    }) as never;
    w.webpackChunksteamui = chunks;
  }

  it("is preferred when present, matching module factory source", () => {
    const target = () => 1;
    setWebpack({ "7": () => ({ a: target }), "8": () => ({ b: () => 2 }) });
    setDfl({ "chunk~x.js": { decoy: target } });
    expect(getBackend()).toBe("webpack");
    expect(findExportInModule(["7"], (v): v is unknown => typeof v === "function")).toBe(target);
  });
});

describe("class maps", () => {
  it("prefers Steam's own scope maps on vite", () => {
    setDfl({ "chunk~a.js": { m: { TopCapsule: "i9-", ImgSrc: "o-" } } });
    expect(findClassMap(["TopCapsule", "ImgSrc"])).toEqual({
      TopCapsule: "i9-",
      ImgSrc: "o-",
    });
  });

  it("falls back to our generated table for this CLSTAMP", () => {
    setDfl({ "chunk~a.js": {} });
    w.CLSTAMP = "11272995";
    const about = findClassMap([
      "GameDescription",
      "AssociationList",
      "FeaturesList",
      "DeckVerifiedInfo",
    ]);
    expect(about.GameDescription).toMatch(/-$/);
    expect(about.FeaturesList).toMatch(/-$/);
  });

  it("carries the newest table forward and none backward", () => {
    w.CLSTAMP = "99999999";
    expect(ourClassTable().length).toBeGreaterThan(100);
    w.CLSTAMP = "1";
    expect(ourClassTable()).toEqual([]);
  });

  it("falls back to Decky's per-build tables", () => {
    setDfl({ "chunk~a.js": {} });
    w.DFL = { fooClasses: { OnlyInDecky: "d1-", AlsoDecky: "d2-" } };
    expect(findClassMap(["OnlyInDecky", "AlsoDecky"])).toEqual({
      OnlyInDecky: "d1-",
      AlsoDecky: "d2-",
    });
  });

  it("honours exact key sets", () => {
    setDfl({ "chunk~a.js": { big: { Container: "c", Icon: "i", Label: "l", X: "x" } } });
    expect(findClassMap(["Container", "Icon", "Label"], true)).toEqual({});
  });
});

describe("surface health", () => {
  it("records reports and warns once per surface and state", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    reportSurface("tiles", "off", { detail: "memo", cost: "store logos" });
    reportSurface("tiles", "off", { detail: "memo", cost: "store logos" });
    reportSurface("menu", "ok");
    expect(warn).toHaveBeenCalledTimes(1);
    expect(String(warn.mock.calls[0][0])).toContain("store logos unavailable");
    const t = surfaceReports();
    expect(t.tiles.state).toBe("off");
    expect(t.menu.state).toBe("ok");
    expect(t.menu.backend).toBe("none");
  });
});
