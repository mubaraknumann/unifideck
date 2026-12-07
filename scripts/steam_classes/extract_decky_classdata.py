"""Extract Decky's per-build class tables (@decky/ui `classData`).

Decky Loader ships hand-built class maps for Vite builds of Steam, keyed by
Steam UI changelist, inside @decky/ui's `utils/classData/index.js`. This
pulls the `mappings` object out of either that file or the running
loader's frontend source map, and writes it as JSON for build_table.py.

Usage:
  python3 scripts/steam_classes/extract_decky_classdata.py [SOURCE]

SOURCE: a classData `index.js`, a source map that embeds it, or omitted to
read the running Decky Loader (http://127.0.0.1:1337/frontend/).
Writes scripts/steam_classes/decky_classdata.json.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).parent / "decky_classdata.json"
LOADER = "http://127.0.0.1:1337/frontend/"


def _mappings_from_js(js: str) -> dict:
    start = js.index("const mappings")
    end = js.index("const ver", start)
    body = js[start:end]
    return json.loads(body[body.index("{") : body.rindex("}") + 1])


def _from_sourcemap(text: str) -> dict | None:
    data = json.loads(text)
    for name, content in zip(
        data.get("sources", []), data.get("sourcesContent") or [], strict=False
    ):
        if content and "classData" in name and "const mappings" in content:
            return _mappings_from_js(content)
    return None


def _from_loader() -> dict:
    index = urllib.request.urlopen(LOADER + "index.js", timeout=10).read().decode()
    seen: set[str] = set()
    queue = re.findall(r"\./(chunk-[\w-]+\.js)", index)
    while queue:
        chunk = queue.pop()
        if chunk in seen:
            continue
        seen.add(chunk)
        js = urllib.request.urlopen(LOADER + chunk, timeout=10).read().decode()
        queue += re.findall(r"\./(chunk-[\w-]+\.js)", js)
        if "playSectionClasses" not in js:
            continue
        try:
            smap = urllib.request.urlopen(LOADER + chunk + ".map", timeout=10).read().decode()
        except OSError:
            continue
        found = _from_sourcemap(smap)
        if found:
            return found
    raise SystemExit("classData not found in the running Decky Loader")


def main() -> int:
    if len(sys.argv) > 1:
        text = Path(sys.argv[1]).read_text(encoding="utf-8")
        mappings = (
            _from_sourcemap(text) if text.lstrip().startswith("{") else _mappings_from_js(text)
        )
        if mappings is None:
            raise SystemExit("no classData in that source map")
    else:
        mappings = _from_loader()
    OUT.write_text(json.dumps(mappings, indent=1, sort_keys=True) + "\n")
    stamps = ", ".join(sorted(mappings))
    print(f"wrote {OUT.name}: changelists {stamps}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
