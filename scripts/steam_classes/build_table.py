"""Build Unifideck's Steam class-name table for a Vite build of Steam's UI.

Vite builds of Steam's UI (beta, late 2026) erased most readable CSS-module
names from the JavaScript. This recovers them: every CSS module of the last
webpack build (readable key -> old hash, from SteamTracking's history) is
carried over to the new build by matching each old class's CSS rules to the
new build's (see matcher.py). Readable names the new build still exposes are
used verbatim and double as the accuracy check.

Usage:
  python3 scripts/steam_classes/build_table.py OLD_STEAMUI NEW_STEAMUI

OLD_STEAMUI: a webpack-era `ClientExtracted/steamui` from SteamTracking
             (see scripts/steam_classes/README.md for fetching it).
NEW_STEAMUI: the installed `~/.local/share/Steam/steamui`.

Writes:
  scripts/steam_classes/tables/<changelist>.json   every class found, with
      its evidence (exact / css votes / unmatched): the permanent record.
  src/lib/steam-bridge/steam-modules/class-tables/<changelist>.json
      the compact runtime table the plugin ships (confident entries only),
      and regenerates that folder's index.ts.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from css_rules import Rule, parse_css
from js_maps import ClassMap, vite_truth, webpack_maps
from matcher import Match, match_classes

#: Matches below this many agreeing rule votes, or this vote share, are
#: recorded but left out of the runtime table.
MIN_VOTES = 1
MIN_CONFIDENCE = 0.6


@dataclass
class Build:
    changelist: str
    maps: list[ClassMap]
    rules: list[Rule]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_build(root: Path, webpack: bool) -> Build:
    changelist = (
        _read(root / "changelist.txt").strip() if (root / "changelist.txt").exists() else "unknown"
    )
    maps: list[ClassMap] = []
    for js in sorted(root.glob("*.js")):
        text = _read(js)
        maps += webpack_maps(text, js.name) if webpack else vite_truth(text, js.name)
    rules: list[Rule] = []
    for css in sorted((root / "css").glob("*.css")):
        rules += parse_css(_read(css), css.name)
    return Build(changelist, maps, rules)


def _counterpart(new_map: ClassMap, old_maps: list[ClassMap]) -> ClassMap | None:
    """The old module holding the new object's readable keys: at least 80%
    of them and three or more, and no other module holding as many (a new
    object may expose only part of its module)."""
    keys = set(new_map.classes)
    scored = sorted(
        ((len(keys & set(om.classes)), i) for i, om in enumerate(old_maps)),
        reverse=True,
    )
    if not scored:
        return None
    best, i = scored[0]
    runner = scored[1][0] if len(scored) > 1 else 0
    if best < 3 or best < 0.8 * len(keys) or best == runner:
        return None
    return old_maps[i]


def truth_pairs(old_maps: list[ClassMap], new_maps: list[ClassMap]) -> dict[str, str]:
    """Old hash -> new hash, from readable names present in both builds."""
    pairs: dict[str, str] = {}
    for nm in new_maps:
        om = _counterpart(nm, old_maps)
        if not om:
            continue
        for key, nh in nm.classes.items():
            oh = om.classes.get(key)
            if oh and oh != nh:
                pairs[oh] = nh
    return pairs


DECKY_CLASSDATA = Path(__file__).parent / "decky_classdata.json"


def decky_maps(changelist: str) -> tuple[str, dict[str, dict[str, str]]]:
    """Decky's hand-built maps for this build: the newest table at or below
    `changelist` (Decky carries tables forward the same way)."""
    if not DECKY_CLASSDATA.exists():
        return "", {}
    tables = json.loads(DECKY_CLASSDATA.read_text())
    try:
        current = int(changelist)
    except ValueError:
        return "", {}
    usable = sorted((int(k) for k in tables if int(k) <= current), reverse=True)
    if not usable:
        return "", {}
    return str(usable[0]), tables[str(usable[0])]


def _merge_decky(modules: list[dict], decky: dict[str, dict[str, str]], stats: dict) -> None:
    """Fold Decky's maps into ours.

    Each Decky map is recorded as its own module (`decky:<name>`), values
    verbatim: some carry CSS-modules `composes:` partners ("A B") that rule
    matching cannot see, since the link between a class and the class it
    composes exists only in Steam's source. Decky's values also fill keys our
    matcher left unmatched in the module they belong to. Where both have a
    value, ours stays (checked against the CSS) and Decky's is recorded.
    """
    for name, cm in decky.items():
        dkeys = set(cm)
        for mod in modules:
            mkeys = set(mod["evidence"])
            shared = dkeys & mkeys
            if len(shared) < max(2, int(0.8 * len(mkeys))):
                continue
            # Same module only if the values already agree somewhere.
            agree = any(
                mod["classes"].get(k) and mod["classes"][k] in cm[k].split() for k in shared
            )
            if not agree:
                continue
            for k in shared:
                ev = mod["evidence"][k]
                if ev["via"] in ("unmatched", "css-low"):
                    mod["classes"][k] = cm[k]
                    mod["evidence"][k] = {
                        "via": "decky-fill",
                        "decky_map": name,
                        **{x: ev[x] for x in ("old",) if x in ev},
                    }
                    stats["decky_fill"] += 1
                elif mod["classes"].get(k) != cm[k]:
                    ev["decky"] = cm[k]
        modules.append(
            {
                "source": f"decky:{name}",
                "classes": dict(cm),
                "evidence": {k: {"via": "decky"} for k in cm},
            }
        )
        stats["decky"] += len(cm)


def build(old: Build, new: Build) -> dict:
    matches = match_classes(old.rules, new.rules, [set(m.classes.values()) for m in old.maps])
    truth = truth_pairs(old.maps, new.maps)
    modules = []
    stats = {
        "exact": 0,
        "matched": 0,
        "low_confidence": 0,
        "unmatched": 0,
        "values": 0,
        "decky": 0,
        "decky_fill": 0,
    }
    for om in old.maps:
        classes: dict[str, str] = {}
        evidence: dict[str, dict] = {}
        for key, oh in om.classes.items():
            if oh in truth:
                classes[key] = truth[oh]
                evidence[key] = {"via": "exact"}
                stats["exact"] += 1
                continue
            m: Match | None = matches.get(oh)
            if m is None:
                if " " in oh or not oh or len(oh) < 12:
                    # A CSS value export (`800ms`), not a class.
                    classes[key] = oh
                    evidence[key] = {"via": "value"}
                    stats["values"] += 1
                else:
                    evidence[key] = {"via": "unmatched", "old": oh}
                    stats["unmatched"] += 1
                continue
            ok = m.votes >= MIN_VOTES and m.confidence >= MIN_CONFIDENCE
            evidence[key] = {
                "via": "css" if ok else "css-low",
                "old": oh,
                "votes": m.votes,
                "confidence": round(m.confidence, 3),
            }
            if ok:
                classes[key] = m.new
                stats["matched"] += 1
            else:
                evidence[key]["candidate"] = m.new
                stats["low_confidence"] += 1
        modules.append({"source": om.source, "classes": classes, "evidence": evidence})
    decky_stamp, decky = decky_maps(new.changelist)
    _merge_decky(modules, decky, stats)
    stats["unmatched"] -= stats["decky_fill"]
    return {
        "changelist": new.changelist,
        "from_changelist": old.changelist,
        "decky_changelist": decky_stamp,
        "stats": stats,
        "modules": modules,
    }


def runtime_table(table: dict) -> dict:
    """The compact form the plugin ships: one entry per module, its keys
    space-separated and its values `|`-separated (a value may hold several
    classes), confident entries only."""
    # CSS value exports (`BodyGutter: "16px"`) belong to the map too: a key
    # set that names one only matches when it is present.
    usable = ("exact", "css", "decky", "decky-fill", "value")
    out = []
    seen = set()
    for mod in table["modules"]:
        keys = [k for k in mod["classes"] if mod["evidence"][k]["via"] in usable]
        if len(keys) < 2:
            continue
        entry = (" ".join(keys), "|".join(mod["classes"][k] for k in keys))
        if entry in seen:
            continue
        seen.add(entry)
        out.append(list(entry))
    return {"changelist": table["changelist"], "maps": out}


REPO = Path(__file__).resolve().parents[2]
RECORD_DIR = REPO / "scripts" / "steam_classes" / "tables"
RUNTIME_DIR = REPO / "src" / "lib" / "steam-bridge" / "steam-modules" / "class-tables"


def write_runtime_index() -> None:
    """Regenerate `class-tables/index.ts`: every runtime table, by
    changelist."""
    tables = sorted(int(p.stem) for p in RUNTIME_DIR.glob("*.json") if p.stem.isdigit())
    lines = [
        "// Generated by scripts/steam_classes/build_table.py. Do not edit.",
        "// One runtime class table per Steam UI changelist (window.CLSTAMP).",
        "",
    ]
    lines += [f'import t{cl} from "./{cl}.json";' for cl in tables]
    lines += [
        "",
        "export interface RuntimeClassTable {",
        "  changelist: string;",
        "  /** [readable keys, space-separated; their values, `|`-separated] */",
        "  maps: Array<[string, string]>;",
        "}",
        "",
        "export const CLASS_TABLES: Record<number, RuntimeClassTable> = {",
    ]
    lines += [f"  {cl}: t{cl} as RuntimeClassTable," for cl in tables]
    lines += ["};", ""]
    (RUNTIME_DIR / "index.ts").write_text("\n".join(lines))


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    old_dir, new_dir = (Path(a).expanduser() for a in sys.argv[1:])
    old = load_build(old_dir, webpack=True)
    new = load_build(new_dir, webpack=False)
    table = build(old, new)
    RECORD_DIR.mkdir(parents=True, exist_ok=True)
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    record = RECORD_DIR / f"{table['changelist']}.json"
    record.write_text(json.dumps(table, indent=1) + "\n")
    runtime = RUNTIME_DIR / f"{table['changelist']}.json"
    runtime.write_text(json.dumps(runtime_table(table), separators=(",", ":")) + "\n")
    write_runtime_index()
    print(json.dumps(table["stats"]))
    print(f"recorded every class: {record.relative_to(REPO)}")
    print(f"runtime table:        {runtime.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
