"""The Steam class-table generator (scripts/steam_classes).

Synthetic webpack-era and Vite-era builds reproduce what the real ones do
to the same stylesheet (measured on CL 11229305 -> 11272995): classes
renamed, declarations reordered and minified, longhands merged into
shorthands, files regrouped, and generic one-property rules that only their
position identifies.
"""

from __future__ import annotations

import importlib
import sys

import pytest
from _repo_root import find_repo_file

_SCRIPTS = find_repo_file("scripts/steam_classes/matcher.py")
if _SCRIPTS is None:  # pragma: no cover - out-of-tree run without scripts/
    pytest.fail("scripts/steam_classes not found from the test suite")
sys.path.insert(0, str(_SCRIPTS.parent))

css_rules = importlib.import_module("css_rules")
js_maps = importlib.import_module("js_maps")
matcher = importlib.import_module("matcher")
build_table = importlib.import_module("build_table")

OLD_CSS = """
._1oldHeaderHashAAAAAA { --header-height: 24vw; }
.BasicUI ._1oldHeaderHashAAAAAA { --header-height: calc(80px + 20vw); }
._1oldHeaderHashAAAAAA {
  height: var(--header-height);
  width: 100%;
  background-color: #141414;
}
._1oldHeaderHashAAAAAA ._2oldEdgeHashBBBBBBBB { opacity: 0; }
._1oldHeaderHashAAAAAA ._2oldEdgeHashBBBBBBBB._3oldActiveHashCCCCCC {
  opacity: 1 !important;
  background: rgba(0, 0, 0, 0);
}
._4oldRoundHashDDDDDDD {
  border-top-left-radius: 4px;
  border-top-right-radius: 4px;
  border-bottom-left-radius: 4px;
  border-bottom-right-radius: 4px;
  left: 0px;
}
._5oldGapAHashEEEEEEEE { margin-top: 8px; }
._6oldGapBHashFFFFFFFF { margin-top: 12px; }
@media (max-width: 800px) {
  ._1oldHeaderHashAAAAAA { height: 50px; }
}
"""

# The same stylesheet as the new build ships it.
NEW_CSS = (
    ".i9KcRmbfbvg-{--header-height:24vw}"
    ".BasicUI .i9KcRmbfbvg-{--header-height:calc(80px + 20vw)}"
    ".i9KcRmbfbvg-{background-color:#141414;width:100%;height:var(--header-height)}"
    ".i9KcRmbfbvg- .qugr6Zt0UpU-{opacity:0}"
    ".i9KcRmbfbvg- .qugr6Zt0UpU-.rotRuUkbxFk-{background:0 0;opacity:1!important}"
    ".R0undNewXy0-{border-radius:4px;inset-inline-start:0}"
    ".G4pANewaaa0-{margin-top:8px}"
    ".G4pBNewbbb0-{margin-top:12px}"
    "@media (width<=800px){.i9KcRmbfbvg-{height:50px}}"
)

OLD_JS = """
    var vn = {
        11804: (ae) => {
          ae.exports = {
            TopCapsule: "_1oldHeaderHashAAAAAA",
            BoxSizerEdge: "_2oldEdgeHashBBBBBBBB",
            Middle: "_3oldActiveHashCCCCCC",
            Rounded: "_4oldRoundHashDDDDDDD",
            GapA: "_5oldGapAHashEEEEEEEE",
            GapB: "_6oldGapBHashFFFFFFFF",
            "duration-app-launch": "800ms",
          };
        },
"""

# Readable names the new build still exposes (namespace object).
NEW_JS = (
    "x({TopCapsule:()=>KM,BoxSizerEdge:()=>JM,Middle:()=>YM}),"
    "KM=`i9KcRmbfbvg-`,JM=`qugr6Zt0UpU-`,YM=`rotRuUkbxFk-`;"
)

EXPECTED = {
    "_1oldHeaderHashAAAAAA": "i9KcRmbfbvg-",
    "_2oldEdgeHashBBBBBBBB": "qugr6Zt0UpU-",
    "_3oldActiveHashCCCCCC": "rotRuUkbxFk-",
    "_4oldRoundHashDDDDDDD": "R0undNewXy0-",
    "_5oldGapAHashEEEEEEEE": "G4pANewaaa0-",
    "_6oldGapBHashFFFFFFFF": "G4pBNewbbb0-",
}


def _builds():
    old_rules = css_rules.parse_css(OLD_CSS, "sp.css")
    new_rules = css_rules.parse_css(NEW_CSS, "chunk~5ad.css")
    old_maps = js_maps.webpack_maps(OLD_JS, "sp.js")
    new_maps = js_maps.vite_truth(NEW_JS, "chunk~5ad.js")
    return old_rules, new_rules, old_maps, new_maps


def test_css_reader_keeps_order_and_context():
    rules = css_rules.parse_css(OLD_CSS, "sp.css")
    assert len(rules) == 9
    assert rules[-1].context.startswith("@media")
    assert "_2oldEdgeHashBBBBBBBB" in rules[3].classes
    minified = css_rules.parse_css(NEW_CSS, "x.css")
    assert [len(r.declarations) for r in minified][:3] == [1, 1, 3]


def test_js_maps_read_both_builds():
    _, _, old_maps, new_maps = _builds()
    assert old_maps[0].classes["TopCapsule"] == "_1oldHeaderHashAAAAAA"
    assert old_maps[0].classes["duration-app-launch"] == "800ms"
    assert new_maps[0].classes == {
        "TopCapsule": "i9KcRmbfbvg-",
        "BoxSizerEdge": "qugr6Zt0UpU-",
        "Middle": "rotRuUkbxFk-",
    }


def test_matcher_recovers_every_class_through_minification():
    old_rules, new_rules, old_maps, _ = _builds()
    modules = [set(m.classes.values()) for m in old_maps]
    found = matcher.match_classes(old_rules, new_rules, modules)
    assert {k: found[k].new for k in EXPECTED} == EXPECTED


def test_shorthand_families_collapse_longhands():
    assert matcher.family("border-top-left-radius") == "border-radius"
    assert matcher.family("left") == "inset"
    assert matcher.family("inset-inline-start") == "inset"
    assert matcher.family("animation-delay") == "animation"
    assert matcher.family("-webkit-mask-image") == "mask"


def test_table_records_every_key_with_its_evidence(monkeypatch, tmp_path):
    old_rules, new_rules, old_maps, new_maps = _builds()
    monkeypatch.setattr(build_table, "DECKY_CLASSDATA", tmp_path / "none.json")
    old = build_table.Build("11229305", old_maps, old_rules)
    new = build_table.Build("11272995", new_maps, new_rules)
    table = build_table.build(old, new)
    mod = table["modules"][0]
    assert mod["classes"]["Rounded"] == "R0undNewXy0-"
    assert mod["evidence"]["TopCapsule"]["via"] == "exact"
    assert mod["evidence"]["Rounded"]["via"] == "css"
    assert mod["evidence"]["duration-app-launch"]["via"] == "value"
    runtime = build_table.runtime_table(table)
    keys, values = runtime["maps"][0]
    assert keys.split(" ")[0] == "TopCapsule"
    assert values.split("|")[0] == "i9KcRmbfbvg-"


def test_decky_maps_merge_and_fill(monkeypatch, tmp_path):
    old_rules, new_rules, old_maps, new_maps = _builds()
    # A key our CSS cannot see (no rules), which Decky's table knows.
    old_maps[0].classes["NoRules"] = "_7oldNoRulesHashGGGGGG"
    decky = tmp_path / "decky.json"
    decky.write_text(
        '{"11270000": {"headerClasses": {"TopCapsule": "i9KcRmbfbvg- shared-",'
        ' "BoxSizerEdge": "qugr6Zt0UpU-", "Middle": "rotRuUkbxFk-",'
        ' "Rounded": "R0undNewXy0-", "GapA": "G4pANewaaa0-",'
        ' "GapB": "G4pBNewbbb0-", "NoRules": "N0RulesNew0-"}}}'
    )
    monkeypatch.setattr(build_table, "DECKY_CLASSDATA", decky)
    table = build_table.build(
        build_table.Build("11229305", old_maps, old_rules),
        build_table.Build("11272995", new_maps, new_rules),
    )
    mod = table["modules"][0]
    assert mod["classes"]["NoRules"] == "N0RulesNew0-"
    assert mod["evidence"]["NoRules"]["via"] == "decky-fill"
    assert mod["evidence"]["TopCapsule"]["decky"] == "i9KcRmbfbvg- shared-"
    assert table["modules"][-1]["source"] == "decky:headerClasses"
    assert table["stats"]["decky_fill"] == 1
