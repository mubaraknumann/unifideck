import { afterEach, describe, expect, it, vi } from "vitest";
import { afterPatch, beforePatch, callOriginal, replacePatch } from "./patcher";
import {
  createReactTreePatcher,
  fakeRenderComponent,
  findInReactTree,
  findInTree,
  wrapReactClass,
  wrapReactType,
} from "./react";
import { gamepadMainWindow, isAppRunning, navigate } from "./navigation";

const g = globalThis as unknown as Record<string, unknown>;
g.window ??= globalThis;
const w = g.window as Record<string, unknown>;

afterEach(() => {
  delete w.SP_REACT;
  delete w.SteamUIStore;
});

describe("patcher", () => {
  it("wraps after, before and instead, and passes `this` through", () => {
    const obj = {
      n: 2,
      calc(x: number) {
        return x * this.n;
      },
    };
    const seen: unknown[] = [];
    const before = beforePatch(obj, "calc", (args) => seen.push(args[0]));
    const after = afterPatch(obj, "calc", (_args, ret) => ret + 1);
    expect(obj.calc(5)).toBe(11);
    expect(seen).toEqual([5]);
    after.unpatch();
    before.unpatch();
    expect(obj.calc(5)).toBe(10);
  });

  it("defers to the original when a replace handler says so", () => {
    const obj = { f: (x: number) => x };
    replacePatch(obj, "f", (args) => (args[0] > 0 ? callOriginal : "neg"));
    expect(obj.f(3)).toBe(3);
    expect(obj.f(-1)).toBe("neg");
  });

  it("removes exactly its own layer from the middle of a stack", () => {
    const obj = { f: () => "o" };
    const a = afterPatch(obj, "f", (_x, r) => `${r}a`);
    const b = afterPatch(obj, "f", (_x, r) => `${r}b`);
    const c = afterPatch(obj, "f", (_x, r) => `${r}c`);
    expect(obj.f()).toBe("oabc");
    b.unpatch();
    expect(obj.f()).toBe("oac");
    c.unpatch();
    a.unpatch();
    expect(obj.f()).toBe("o");
    expect(() => a.unpatch()).toThrow(/already unpatched/);
  });

  it("layers with a foreign Decky patch using the same contract", () => {
    // A patch made by @decky/ui keeps its predecessor in __deckyPatch.
    const obj: Record<string, unknown> = { f: () => 1 };
    const ours = afterPatch(obj, "f", (_x, r) => r + 10);
    // Like @decky/ui's wrapper, it calls whatever its patch's `original`
    // is at call time.
    const theirsPatch = { original: obj.f as () => number };
    const theirs = function () {
      return theirsPatch.original() * 2;
    } as unknown as Record<string, unknown>;
    theirs.__deckyPatch = theirsPatch;
    obj.f = theirs;
    ours.unpatch();
    expect((obj.f as () => number)()).toBe(2);
  });

  it("keeps the original's statics and source", () => {
    function Comp() {
      return null;
    }
    Comp.displayName = "Comp";
    const holder = { Comp: Comp as unknown };
    afterPatch(holder, "Comp", (_a, r) => r);
    const patched = holder.Comp as { displayName?: string };
    expect(patched.displayName).toBe("Comp");
    expect(String(patched)).toContain("function Comp");
  });

  it("can remove itself after one call", () => {
    const obj = { f: () => 1 };
    afterPatch(obj, "f", () => 2, { singleShot: true });
    expect(obj.f()).toBe(2);
    expect(obj.f()).toBe(1);
  });
});

describe("tree search", () => {
  const tree = {
    props: {
      children: [
        { props: { id: "a" } },
        { props: { children: { props: { id: "deep", marker: true } } } },
      ],
    },
  };

  it("finds depth-first through React's walkable keys", () => {
    const hit = findInReactTree<{ props: { id: string } }>(tree, (n) => n?.props?.marker);
    expect(hit?.props.id).toBe("deep");
  });

  it("returns null when nothing matches and honours ignore", () => {
    expect(findInReactTree(tree, (n) => n?.props?.id === "zzz")).toBeNull();
    expect(findInTree(tree, (n) => n?.props?.id === "a", { ignore: ["props"] })).toBeNull();
  });
});

describe("type wrapping", () => {
  it("copies a memo once so patches stay on this element", () => {
    const shared = { $$typeof: Symbol.for("react.memo"), type: () => 1 };
    const el: Record<string, unknown> = { type: shared };
    const copy = wrapReactType(el);
    expect(copy).not.toBe(shared);
    expect(wrapReactType(el)).toBe(copy);
    expect(shared).not.toHaveProperty("__DECKY_WRAPPED");
  });

  it("subclasses a class component once", () => {
    class Base {
      render() {
        return "base";
      }
    }
    const el: Record<string, unknown> = { type: Base };
    const Wrapped = wrapReactClass(el) as typeof Base;
    expect(new Wrapped().render()).toBe("base");
    expect(Wrapped).not.toBe(Base);
    expect(wrapReactClass(el)).toBe(Wrapped);
  });
});

describe("fakeRenderComponent", () => {
  function setReact() {
    const real = {
      useState: () => "real-useState",
      useEffect: () => "real-useEffect",
      useMemo: () => "real-useMemo",
    };
    const dispatcher: Record<string, unknown> = { ...real };
    w.SP_REACT = {
      __CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE: {
        H: dispatcher,
      },
    };
    return dispatcher;
  }

  it("answers hooks with stubs and restores them", () => {
    const d = setReact();
    const out = fakeRenderComponent<{ type: string }>((hooks) => {
      const [v] = (hooks.useState as (x: number) => [number])(7);
      return { type: `rendered ${v}` };
    });
    expect(out.type).toBe("rendered 7");
    expect((d.useState as () => string)()).toBe("real-useState");
    expect((d.useMemo as () => string)()).toBe("real-useMemo");
  });

  it("restores hooks even when the component throws", () => {
    const d = setReact();
    expect(() =>
      fakeRenderComponent(() => {
        throw new Error("boom");
      }),
    ).toThrow("boom");
    expect((d.useEffect as () => string)()).toBe("real-useEffect");
  });
});

describe("createReactTreePatcher", () => {
  it("patches each step's component once and runs the handler last", () => {
    const Leaf = () => ({ props: { leaf: true } });
    const Mid = () => ({ type: Leaf, props: {} });
    const handler = vi.fn((_a: unknown[], ret: unknown) => ({
      ...(ret as object),
      patched: true,
    }));
    const patcher = createReactTreePatcher([(tree) => tree, (tree) => tree], handler);
    const root = { type: Mid, props: {} };
    patcher([], root);
    const midOut = (root.type as () => { type: () => unknown })();
    const leafOut = midOut.type() as { patched?: boolean };
    expect(leafOut.patched).toBe(true);
    expect(handler).toHaveBeenCalledTimes(1);
    // A second render reuses the cached patched type.
    const again = { type: Mid, props: {} };
    patcher([], again);
    expect(again.type).toBe(root.type);
  });
});

describe("navigation", () => {
  it("navigates the focused window, else the Big Picture main one", () => {
    const focused = vi.fn();
    const main = vi.fn();
    w.SteamUIStore = {
      GetFocusedWindowInstance: () => ({ Navigate: focused }),
      WindowStore: { GamepadUIMainWindowInstance: { Navigate: main } },
    };
    expect(navigate("/library/home")).toBe(true);
    expect(focused).toHaveBeenCalledWith("/library/home");
    (w.SteamUIStore as Record<string, unknown>).GetFocusedWindowInstance = () => {
      throw new Error("no focus");
    };
    expect(navigate("/x")).toBe(true);
    expect(main).toHaveBeenCalledWith("/x");
  });

  it("reports no window and no running app when Steam has none", () => {
    expect(navigate("/x")).toBe(false);
    expect(gamepadMainWindow()).toBeNull();
    expect(isAppRunning()).toBe(false);
    w.SteamUIStore = { MainRunningApp: { appid: 1 } };
    expect(isAppRunning()).toBe(true);
  });
});
