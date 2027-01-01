/**
 * `useStorageConfig` setters report what the backend answered.
 *
 * Mocked at `call()`, with the real envelope, because the bug lived in the
 * unwrap: `success` is not part of the payload `useRPC` returns.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const call = vi.hoisted(() => vi.fn());
vi.mock("@decky/api", () => ({ call }));
vi.mock("react", async (original) => ({
  ...(await original<typeof import("react")>()),
  useCallback: (fn: unknown) => fn,
  useEffect: () => undefined,
  useRef: (current: unknown) => ({ current }),
  useState: (initial: unknown) => [initial, vi.fn()],
}));

import { useStorageConfig } from "./useStorageConfig";

const answer = (route: string, envelope: unknown) =>
  call.mockImplementation(async (called: string) =>
    called === route
      ? envelope
      : { success: true, error: null, data: { locations: [], default: "internal" } },
  );

beforeEach(() => {
  call.mockReset();
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

describe("useStorageConfig setters", () => {
  it("accepts a custom folder the backend saved, and refreshes", async () => {
    answer("set_custom_install_path", {
      success: true,
      error: null,
      data: { path: "/games" },
    });
    expect(await useStorageConfig().setCustomPath("/games")).toBe(true);
    expect(call).toHaveBeenCalledWith("get_storage_locations");
  });

  it("reports a refused folder as false instead of throwing", async () => {
    answer("set_custom_install_path", {
      success: false,
      error: "path_not_writable",
      data: { path: "/games" },
    });
    expect(await useStorageConfig().setCustomPath("/games")).toBe(false);
    expect(call).not.toHaveBeenCalledWith("get_storage_locations");
  });

  it("accepts a saved default location", async () => {
    answer("set_default_storage_location", {
      success: true,
      error: null,
      data: { default: "internal" },
    });
    expect(await useStorageConfig().setDefault("internal")).toBe(true);
  });
});
