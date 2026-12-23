import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { _resetDeckyMetadata, isDeckyMetadataHandling } from "./decky-metadata";

const APPID = 3759543982;
const g = globalThis as Record<string, unknown>;

function setRecord(record: unknown): void {
  g.__deckyMetadataCompatibilityRuntime = {
    metadataCache: { [String(APPID)]: record },
  };
}

function setLoader(plugins: string[], disabled: string[] = []): void {
  const named = (names: string[]) => names.map((name) => ({ name }));
  g.DeckyPluginLoader = {
    deckyState: {
      publicState: () => ({
        plugins: named(plugins),
        disabledPlugins: named(disabled),
      }),
    },
  };
}

function clear(): void {
  delete g.__deckyMetadataCompatibilityRuntime;
  delete g.DeckyPluginLoader;
  delete g.appActivityStore;
  _resetDeckyMetadata();
}

describe("isDeckyMetadataHandling", () => {
  beforeEach(clear);
  afterEach(clear);

  it("is false when Decky Metadata was never there", () => {
    expect(isDeckyMetadataHandling(APPID)).toBe(false);
  });

  it("is true for a matched game while the plugin runs", () => {
    setRecord({ steam_appid: 1145360, description: "" });
    setLoader(["Unifideck", "Decky Metadata"]);
    expect(isDeckyMetadataHandling(APPID)).toBe(true);
    expect(isDeckyMetadataHandling(APPID - 0x100000000)).toBe(true);
    expect(isDeckyMetadataHandling(APPID + 1)).toBe(false);
  });

  it("accepts a game found only on IGN", () => {
    setRecord({ steam_appid: null, description: "A game." });
    setLoader(["Decky Metadata"]);
    expect(isDeckyMetadataHandling(APPID)).toBe(true);
  });

  it("ignores a record with nothing to show", () => {
    setRecord({ finished: true, description: "" });
    setLoader(["Decky Metadata"]);
    expect(isDeckyMetadataHandling(APPID)).toBe(false);
  });

  // The records stay on the global object after the plugin unloads.
  it("ignores records left by a removed or disabled plugin", () => {
    setRecord({ steam_appid: 1145360 });
    setLoader(["Unifideck"]);
    expect(isDeckyMetadataHandling(APPID)).toBe(false);
    _resetDeckyMetadata();
    setLoader(["Decky Metadata"], ["Decky Metadata"]);
    expect(isDeckyMetadataHandling(APPID)).toBe(false);
  });

  it("uses the plugin's own mark when the loader cannot be read", () => {
    setRecord({ steam_appid: 1145360 });
    expect(isDeckyMetadataHandling(APPID)).toBe(false);
    _resetDeckyMetadata();
    g.appActivityStore = { __deckyNativeActivityPatched: true };
    expect(isDeckyMetadataHandling(APPID)).toBe(true);
  });
});
