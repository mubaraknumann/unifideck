import { describe, expect, it } from "vitest";
import { busyAppsVersion, isAppBusy, markAppBusy } from "./busy-apps";

describe("busy-apps", () => {
  it("marks a game busy until every holder releases", () => {
    const a = markAppBusy(42);
    const b = markAppBusy(42);
    expect(isAppBusy(42)).toBe(true);
    a();
    expect(isAppBusy(42)).toBe(true);
    b();
    expect(isAppBusy(42)).toBe(false);
  });

  it("ignores a second release from the same holder", () => {
    const a = markAppBusy(7);
    const b = markAppBusy(7);
    a();
    a();
    expect(isAppBusy(7)).toBe(true);
    b();
    expect(isAppBusy(7)).toBe(false);
  });

  it("is false for no game, and bumps the version on every change", () => {
    expect(isAppBusy(null)).toBe(false);
    const v = busyAppsVersion();
    markAppBusy(1)();
    expect(busyAppsVersion()).toBe(v + 2);
  });
});
