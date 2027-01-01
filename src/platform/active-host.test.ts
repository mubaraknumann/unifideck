// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";

const call = vi.hoisted(() => vi.fn());
const reload = vi.hoisted(() => vi.fn());
vi.mock("@decky/api", () => ({ call }));
vi.mock("../lib/plugin-update", () => ({
  getDeckyBackend: () => ({ call: reload }),
}));

import {
  STANDALONE_ACTIVE_KEY,
  checkSteppedAside,
  removeStandaloneUi,
  standaloneIsActive,
  switchToPlugin,
} from "./active-host";

const backendActive = (active: boolean) =>
  call.mockResolvedValue({ success: true, error: null, data: { active } });

describe("active host", () => {
  beforeEach(() => {
    localStorage.clear();
    call.mockReset();
    reload.mockReset();
  });

  it("the plugin works when nobody installed the Unifideck app", async () => {
    backendActive(true);
    expect(standaloneIsActive()).toBe(false);
    await checkSteppedAside();
    expect(reload).not.toHaveBeenCalled();
  });

  it("reloads once into stepping aside when the backend has", async () => {
    backendActive(false);
    await checkSteppedAside();
    expect(standaloneIsActive()).toBe(true);
    expect(reload).toHaveBeenCalledWith("loader/reload_plugin", "Unifideck");
    reload.mockReset();
    await checkSteppedAside();
    expect(reload).not.toHaveBeenCalled();
  });

  it("comes back when the Unifideck app was removed by hand", async () => {
    localStorage.setItem(STANDALONE_ACTIVE_KEY, "1");
    backendActive(true);
    await checkSteppedAside();
    expect(standaloneIsActive()).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("changes nothing when the backend does not answer", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    call.mockRejectedValue(new Error("gone"));
    await checkSteppedAside();
    expect(standaloneIsActive()).toBe(false);
    expect(reload).not.toHaveBeenCalled();
    warn.mockRestore();
  });

  it("switching back clears the mark before the reload", async () => {
    localStorage.setItem(STANDALONE_ACTIVE_KEY, "1");
    call.mockResolvedValue({ success: true, error: null, data: {} });
    reload.mockImplementation(() => expect(standaloneIsActive()).toBe(false));
    await switchToPlugin();
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("closes the open panel, which would belong to the old code", async () => {
    const closeActivePlugin = vi.fn();
    vi.stubGlobal("DeckyPluginLoader", { deckyState: { closeActivePlugin } });
    call.mockResolvedValue({ success: true, error: null, data: {} });
    await switchToPlugin();
    expect(closeActivePlugin).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });

  it("removes what a killed Unifideck app left in Steam", () => {
    removeStandaloneUi();
    const dismount = vi.fn();
    vi.stubGlobal("__unifideckStandalone", { dismount });
    removeStandaloneUi();
    expect(dismount).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });
});
