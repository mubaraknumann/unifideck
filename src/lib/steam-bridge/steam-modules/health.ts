/**
 * Which of our Steam UI surfaces are working on this Steam build.
 *
 * Every surface that reaches into Steam's own code reports here once it
 * knows. A surface that is off or degraded logs ONE warning naming what
 * the user loses and which module system was searched (a degradation that
 * only says "not found" is a silent failure). The table is readable from
 * the Steam UI context as `window.__unifideckSurfaces`, which is what the
 * on-device e2e check asserts against.
 */
import { backendName } from "./index";

export type SurfaceState = "ok" | "degraded" | "off" | "not-needed";

export interface SurfaceReport {
  state: SurfaceState;
  /** Module system searched: "webpack", "vite" or "none". */
  backend: string;
  /** What is missing, for "degraded" / "off"; why, for "not-needed". */
  detail?: string;
  /** What the user sees go missing, for "degraded" / "off". */
  cost?: string;
  at: number;
}

type SurfaceTable = Record<string, SurfaceReport>;

function table(): SurfaceTable {
  const w = window as unknown as { __unifideckSurfaces?: SurfaceTable };
  if (!w.__unifideckSurfaces || typeof w.__unifideckSurfaces !== "object") {
    w.__unifideckSurfaces = {};
  }
  return w.__unifideckSurfaces;
}

const warned = new Set<string>();

/**
 * Record the state of `surface`. For "off" / "degraded", `cost` says what
 * the user loses (e.g. "store logos on library tiles") and is logged once
 * per surface and state.
 */
export function reportSurface(
  surface: string,
  state: SurfaceState,
  opts: { detail?: string; cost?: string } = {},
): void {
  const backend = backendName();
  table()[surface] = { state, backend, ...opts, at: Date.now() };
  if (state !== "off" && state !== "degraded") return;
  const key = `${surface}:${state}:${opts.detail ?? ""}`;
  if (warned.has(key)) return;
  warned.add(key);
  const what = state === "off" ? "turned off" : "degraded";
  console.warn(
    `[Unifideck] ${surface} ${what} on this Steam build (${backend} modules)` +
      (opts.cost ? `: ${opts.cost} unavailable` : "") +
      (opts.detail ? `. Missing: ${opts.detail}` : ""),
  );
}

/** A copy of the current table (tests, diagnostics). */
export function surfaceReports(): SurfaceTable {
  return { ...table() };
}

/** Test hook: forget every report and every warning already logged. */
export function resetSurfaceReports(): void {
  const w = window as unknown as { __unifideckSurfaces?: SurfaceTable };
  w.__unifideckSurfaces = {};
  warned.clear();
}
