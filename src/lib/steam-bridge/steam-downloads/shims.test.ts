// @vitest-environment jsdom
/**
 * The two seams into Steam: the downloads store's maps and
 * `SteamClient.Downloads`. Steam's objects are faked with the measured
 * shapes: MobX observable maps whose `set` lives on the prototype, and a
 * plain object of native functions.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
// The shim toasts a failed action; the toast path is Decky's, not under test.
const toastMock = vi.fn();
vi.mock("../../../services/show-toast", () => ({
  showToast: (...a: unknown[]) => toastMock(...a),
}));
import { installActionShim } from "./actions-shim";
import type { RouteContext } from "./actions";
import { layout } from "./feed";
import { installStoreShim, isDownloadsStore, type SteamDownloadsStore } from "./store-shim";
import { input, ours, queue, steamItem, steamOverview } from "./test-helpers";

/** Stand-in for a MobX ObservableMap: `set` on the prototype. */
class FakeObservableMap<V> {
  data = new Map<string, V>();
  writes: Array<[string, V]> = [];
  get(k: string) {
    return this.data.get(k);
  }
  set(k: string, v: V) {
    this.writes.push([k, v]);
    this.data.set(k, v);
    return this;
  }
}

function fakeStore() {
  const store = {
    m_DownloadItems: new FakeObservableMap<unknown>(),
    m_DownloadOverview: new FakeObservableMap<unknown>(),
    m_DownloadHistory: new FakeObservableMap<unknown>(),
    m_fnCallbackDownloadItemsChanged: { Dispatch: vi.fn() },
    RegisterForDownloadItemsUpdate: () => undefined,
  };
  store.m_DownloadItems.data.set("0", [steamItem(570, { queue_index: 0 })]);
  store.m_DownloadOverview.data.set("0", steamOverview());
  store.m_DownloadHistory.data.set("0", []);
  return store;
}

const tag = (v: unknown) => ({ merged: v });
const merger = { items: tag, overview: tag, history: tag } as never;

describe("store shim", () => {
  it("recognises the store by shape", () => {
    expect(isDownloadsStore(fakeStore())).toBe(true);
    expect(isDownloadsStore({ RegisterForDownloadItemsUpdate: () => 0 })).toBe(false);
    expect(isDownloadsStore(null)).toBe(false);
  });

  it("merges Steam's local writes and remembers Steam's own value", () => {
    const store = fakeStore();
    const shim = installStoreShim(store as unknown as SteamDownloadsStore, merger);
    const steamValue = [steamItem(730)];
    store.m_DownloadItems.set("0", steamValue);
    expect(store.m_DownloadItems.get("0")).toEqual({ merged: steamValue });
    expect(shim.native().items).toBe(steamValue);
    shim.dispose();
  });

  it("leaves remote clients alone", () => {
    const store = fakeStore();
    const shim = installStoreShim(store as unknown as SteamDownloadsStore, merger);
    const remote = [steamItem(1)];
    store.m_DownloadItems.set("7656", remote);
    expect(store.m_DownloadItems.get("7656")).toBe(remote);
    shim.dispose();
  });

  it("refresh re-merges every map and tells the page", () => {
    const store = fakeStore();
    const shim = installStoreShim(store as unknown as SteamDownloadsStore, merger);
    shim.refresh();
    expect(store.m_DownloadOverview.get("0")).toEqual({ merged: steamOverview() });
    expect(store.m_DownloadHistory.get("0")).toEqual({ merged: [] });
    expect(store.m_fnCallbackDownloadItemsChanged.Dispatch).toHaveBeenCalledWith(true);
    shim.dispose();
  });

  it("dispose restores set and writes Steam's own values back", () => {
    const store = fakeStore();
    const shim = installStoreShim(store as unknown as SteamDownloadsStore, merger);
    const steamValue = [steamItem(730)];
    store.m_DownloadItems.set("0", steamValue);
    shim.dispose();
    expect(store.m_DownloadItems.get("0")).toBe(steamValue);
    store.m_DownloadItems.set("0", [steamItem(1)]);
    expect(store.m_DownloadItems.get("0")).toEqual([steamItem(1)]);
  });

  it("a merge that throws still stores Steam's value", () => {
    const store = fakeStore();
    const bad = {
      items: () => {
        throw new Error("x");
      },
      overview: tag,
      history: tag,
    } as never;
    const err = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const shim = installStoreShim(store as unknown as SteamDownloadsStore, bad);
    const v = [steamItem(9)];
    store.m_DownloadItems.set("0", v);
    expect(store.m_DownloadItems.get("0")).toBe(v);
    shim.dispose();
    err.mockRestore();
  });

  it("a second install after a reload without dispose never wraps a wrapper", () => {
    const store = fakeStore();
    installStoreShim(store as unknown as SteamDownloadsStore, merger);
    const shim2 = installStoreShim(store as unknown as SteamDownloadsStore, merger);
    store.m_DownloadItems.set("0", [steamItem(1)]);
    // merged once, not twice
    expect(store.m_DownloadItems.get("0")).toEqual({ merged: [steamItem(1)] });
    shim2.dispose();
  });
});

describe("action shim", () => {
  const A = 3_000_000_001;
  afterEach(() => {
    delete (window as unknown as { appStore?: unknown }).appStore;
  });

  function setup() {
    const native = {
      PauseAppUpdate: vi.fn(() => Promise.resolve()),
      SetQueueIndex: vi.fn(() => Promise.resolve()),
      EnableAllDownloads: vi.fn(() => Promise.resolve()),
      RemoveFromDownloadList: vi.fn(() => Promise.resolve()),
      RegisterForDownloadItems: vi.fn(),
    };
    const downloads: Record<string, unknown> = { ...native };
    const rpc = {
      pause: vi.fn(() => Promise.resolve()),
      resume: vi.fn(() => Promise.resolve()),
      setPaused: vi.fn(() => Promise.resolve()),
      move: vi.fn(() => Promise.resolve()),
      cancel: vi.fn(() => Promise.resolve()),
      clearHistory: vi.fn(() => Promise.resolve()),
    };
    const running = ours("1", { status: "running" });
    const q = queue({ current: running, active: [running] });
    const ctx = (): RouteContext => ({
      layout: layout(
        input(q, { items: [steamItem(570, { queue_index: 0 })], overview: steamOverview() }),
      ),
      queue: q,
      rpc,
    });
    const dispose = installActionShim(downloads, ctx);
    return { native, downloads, rpc, dispose };
  }

  it("our appid reaches our backend, not Steam", async () => {
    const { native, downloads, rpc, dispose } = setup();
    await (downloads.PauseAppUpdate as (...a: unknown[]) => Promise<unknown>)(A, "0");
    expect(rpc.pause).toHaveBeenCalled();
    expect(native.PauseAppUpdate).not.toHaveBeenCalled();
    dispose();
  });

  it("Steam's appid reaches Steam, index translated", () => {
    const { native, downloads, dispose } = setup();
    (downloads.SetQueueIndex as (...a: unknown[]) => unknown)(570, 1, "0");
    expect(native.SetQueueIndex).toHaveBeenCalledWith(570, 0, "0");
    dispose();
  });

  it("pause all reaches both", async () => {
    const { native, downloads, rpc, dispose } = setup();
    await (downloads.EnableAllDownloads as (...a: unknown[]) => Promise<unknown>)(false, "0");
    expect(native.EnableAllDownloads).toHaveBeenCalledWith(false, "0");
    expect(rpc.setPaused).toHaveBeenCalledWith(true);
    dispose();
  });

  it("any other shortcut appid is dropped, never sent to Steam", async () => {
    (window as unknown as { appStore: unknown }).appStore = {
      GetAppOverviewByAppID: (id: number) =>
        id === 4_000_000_000 ? { app_type: 1073741824 } : { app_type: 1 },
    };
    const log = vi.spyOn(console, "log").mockImplementation(() => undefined);
    const { native, downloads, dispose } = setup();
    await (downloads.RemoveFromDownloadList as (...a: unknown[]) => Promise<unknown>)(
      4_000_000_000,
      "0",
    );
    expect(native.RemoveFromDownloadList).not.toHaveBeenCalled();
    await (downloads.RemoveFromDownloadList as (...a: unknown[]) => Promise<unknown>)(570, "0");
    expect(native.RemoveFromDownloadList).toHaveBeenCalledWith(570, "0");
    dispose();
    log.mockRestore();
  });

  it("registration methods are not wrapped; dispose restores the rest", () => {
    const { native, downloads, dispose } = setup();
    expect(downloads.RegisterForDownloadItems).toBe(native.RegisterForDownloadItems);
    dispose();
    expect(downloads.PauseAppUpdate).toBe(native.PauseAppUpdate);
    expect(downloads.SetQueueIndex).toBe(native.SetQueueIndex);
  });

  it("a backend failure is logged, not thrown into Steam's UI", async () => {
    const { downloads, rpc, dispose } = setup();
    rpc.pause.mockImplementation(() => Promise.reject(new Error("boom")));
    const err = vi.spyOn(console, "error").mockImplementation(() => undefined);
    await expect(
      (downloads.PauseAppUpdate as (...a: unknown[]) => Promise<unknown>)(A, "0"),
    ).resolves.toBeUndefined();
    expect(err).toHaveBeenCalled();
    err.mockRestore();
    dispose();
  });
});
