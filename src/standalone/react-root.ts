/** The top fiber of Steam's UI, or null while it has not rendered yet. */
export function steamReactRoot(): unknown {
  const element = document.getElementById("root") as unknown as Record<
    string,
    unknown
  > | null;
  const key =
    element &&
    Object.keys(element).find((k) => k.startsWith("__reactContainer$"));
  return key ? element[key] ?? null : null;
}
