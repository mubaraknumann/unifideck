/**
 * Pure formatting helpers shared by the whole frontend.
 *
 * One copy of each: these used to be redefined per component (two
 * `formatTs`, three `formatBytes`, three `formatSize`), with small
 * disagreements about rounding and about what an empty value prints.
 */

/** Binary byte count, e.g. `1536` → "1.5 KB", `250 * 1024**3` → "250 GB".
 *  Missing or non-positive input prints "—". */
export function formatBytes(bytes: number | undefined | null): string {
  if (!bytes || bytes <= 0) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let v = bytes;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(v >= 100 || i === 0 ? 0 : 1)} ${units[i]}`;
}

/** Decimal size in GB/MB, matching what storage pickers report for free
 *  space (disk vendors and Steam use decimal units there). */
export function formatDecimalSize(bytes: number): string {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  if (bytes <= 0) return "0 MB";
  return `${Math.max(1, Math.round(bytes / 1e6))} MB`;
}

/** Unix seconds → short local date and time. Missing input prints "—". */
export function formatTimestamp(ts: number | undefined | null): string {
  if (!ts) return "—";
  return new Date(ts * 1000).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
