"""Score the CSS matcher against the readable names the new build still has.

Usage: python3 scripts/steam_classes/evaluate.py OLD_STEAMUI NEW_STEAMUI
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from build_table import load_build, truth_pairs
from matcher import match_classes


def main() -> int:
    old_dir, new_dir = Path(sys.argv[1]), Path(sys.argv[2])
    old = load_build(old_dir, webpack=True)
    new = load_build(new_dir, webpack=False)
    matches = match_classes(old.rules, new.rules, [set(m.classes.values()) for m in old.maps])
    truth = truth_pairs(old.maps, new.maps)
    right = wrong = missing = 0
    wrong_examples = []
    for oh, nh in truth.items():
        m = matches.get(oh)
        if m is None:
            missing += 1
        elif m.new == nh:
            right += 1
        else:
            wrong += 1
            if len(wrong_examples) < 12:
                wrong_examples.append((oh, nh, m.new, round(m.confidence, 2), m.votes))
    total = len(truth)
    print(f"truth pairs: {total}")
    print(f"right: {right}  wrong: {wrong}  unmatched: {missing}")
    if right + wrong:
        print(f"precision: {right / (right + wrong):.4f}  recall: {right / total:.4f}")
    for ex in wrong_examples:
        print("  wrong:", ex)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
