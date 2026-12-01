"""Match old (webpack) CSS class hashes to new (Vite) ones by their rules.

Both builds come from the same stylesheets, so every class keeps the same
rules: same selector shapes, the same declarations (reordered and minified
by the new build's CSS tool), in the same order within its module. A class
is matched by the rules it appears in:

1. Anchors: a rule whose selector shape and declaration fingerprint occur
   exactly once in each build pairs those two rules, and the classes at the
   same selector positions are paired.
2. Propagation: a rule whose selector holds an already-paired class can
   only pair with new rules holding the partner class at the same position;
   the remaining candidates are scored by declaration overlap.
3. Votes: every rule pairing votes for its class pairs; each old class takes
   its best-voted new class, one-to-one, with a confidence.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from css_rules import Rule

_CLASS_TOKEN = re.compile(r"\.(-?[A-Za-z_][\w-]*)")
_SPACES = re.compile(r"\s+")


def _norm_value(value: str) -> str:
    v = value.lower().replace("!important", " !important")
    v = _SPACES.sub(" ", v).strip()
    v = re.sub(r"\s*([,()/])\s*", r"\1", v)
    v = re.sub(r"(?<![\w.-])0(?:px|em|rem|%|vw|vh|s|ms)\b", "0", v)
    v = re.sub(r"(?<![\w])0\.(\d)", r".\1", v)
    return v.replace("../images/", "/images/").replace('"', "").replace("'", "")


_FAMILIES = (
    ("border-top-left-radius", "border-radius"),
    ("border-top-right-radius", "border-radius"),
    ("border-bottom-left-radius", "border-radius"),
    ("border-bottom-right-radius", "border-radius"),
    ("border-start-start-radius", "border-radius"),
    ("border-start-end-radius", "border-radius"),
    ("border-end-start-radius", "border-radius"),
    ("border-end-end-radius", "border-radius"),
)
_PREFIX_FAMILIES = (
    "animation",
    "transition",
    "margin",
    "padding",
    "inset",
    "flex",
    "grid",
    "font",
    "background",
    "overflow",
    "mask",
    "outline",
    "list-style",
    "text-decoration",
    "border-image",
    "place",
    "columns",
    "scroll-margin",
    "scroll-padding",
)
_INSET = {"top", "left", "right", "bottom"}
_GAP = {"gap", "row-gap", "column-gap", "grid-gap", "grid-row-gap", "grid-column-gap"}


def family(prop: str) -> str:
    """The shorthand family a property collapses into when the new build's
    CSS tool merges longhands (`border-*-radius` -> `border-radius`,
    `left` -> `inset-inline-start`, `animation-*` -> `animation`)."""
    p = re.sub(r"^-(webkit|moz|ms)-", "", prop)
    for long, short in _FAMILIES:
        if p == long:
            return short
    if p in _INSET or p.startswith("inset"):
        return "inset"
    if p in _GAP:
        return "gap"
    if p.startswith("border-") and not p.startswith("border-image") and "radius" not in p:
        return "border"
    if p in ("border",):
        return "border"
    if p in ("align-items", "align-content", "justify-content", "justify-items"):
        return p
    for fam in _PREFIX_FAMILIES:
        if p == fam or p.startswith(fam + "-"):
            return fam
    return p


def _context_key(context: str) -> str:
    # The new build rewrites media queries (`max-width:` -> `width<=`);
    # keep only that a rule is conditional and on what feature family.
    if not context:
        return ""
    words = re.findall(
        r"@\w+|hover|pointer|width|height|prefers-[\w-]+|orientation", context.lower()
    )
    return " ".join(sorted(set(words)))


def selector_shape(selector: str) -> tuple[str, list[str]]:
    """The selector with every class replaced by `.#`, and its classes in
    order."""
    classes = _CLASS_TOKEN.findall(selector)
    shape = _CLASS_TOKEN.sub(".#", selector)
    shape = _SPACES.sub(" ", shape)
    shape = re.sub(r"\s*([>+~,])\s*", r"\1", shape)
    return shape, classes


@dataclass
class RuleView:
    rule: Rule
    shape: str
    slots: list[str]  # classes in selector order, across all selectors
    props: frozenset[str]
    decls: frozenset[str]

    @property
    def fingerprint(self) -> tuple[str, str, frozenset[str]]:
        return (self.shape, _context_key(self.rule.context), self.props)


def view(rule: Rule) -> RuleView:
    shapes, slots = [], []
    for sel in rule.selectors:
        shape, classes = selector_shape(sel)
        shapes.append(shape)
        slots.extend(classes)
    props = frozenset(family(p) for p, _ in rule.declarations)
    decls = frozenset(f"{p}:{_norm_value(v)}" for p, v in rule.declarations)
    return RuleView(rule, ",".join(shapes), slots, props, decls)


def _similarity(a: RuleView, b: RuleView) -> float:
    if not a.props and not b.props:
        return 1.0
    p = len(a.props & b.props) / max(1, len(a.props | b.props))
    d = len(a.decls & b.decls) / max(1, len(a.decls | b.decls))
    return 0.6 * p + 0.4 * d


@dataclass
class Match:
    new: str
    votes: int
    total: int

    @property
    def confidence(self) -> float:
        return self.votes / max(1, self.total)


def _lcs_pairs(a: list, b: list) -> list[tuple[int, int]]:
    """Index pairs of a longest common subsequence of `a` and `b`."""
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for x in range(n - 1, -1, -1):
        for y in range(m - 1, -1, -1):
            dp[x][y] = dp[x + 1][y + 1] + 1 if a[x] == b[y] else max(dp[x + 1][y], dp[x][y + 1])
    out, x, y = [], 0, 0
    while x < n and y < m:
        if a[x] == b[y]:
            out.append((x, y))
            x += 1
            y += 1
        elif dp[x + 1][y] >= dp[x][y + 1]:
            x += 1
        else:
            y += 1
    return out


class _Matcher:
    """State of one old-build -> new-build matching run (see module doc)."""

    MAX_RUN = 400
    MAX_GAP = 80

    def __init__(self, old_rules: list[Rule], new_rules: list[Rule], modules: list[set[str]]):
        self.old = [view(r) for r in old_rules if r.classes]
        self.new = [view(r) for r in new_rules if r.classes]
        self.modules = modules
        self.votes: dict[str, Counter[str]] = defaultdict(Counter)
        self.partner: dict[int, int] = {}
        self.paired_new: set[int] = set()
        self.by_key: dict[tuple[str, str], list[int]] = defaultdict(list)
        for i, nv in enumerate(self.new):
            self.by_key[self.key_of(nv)].append(i)
        self.old_index: dict[str, list[int]] = defaultdict(list)
        for i, ov in enumerate(self.old):
            for c in ov.rule.classes:
                self.old_index[c].append(i)

    @staticmethod
    def key_of(v: RuleView) -> tuple[str, str]:
        return (v.shape, _context_key(v.rule.context))

    def pair(self, oi: int, ni: int, weight: int) -> None:
        self.partner[oi] = ni
        self.paired_new.add(ni)
        for oc, nc in zip(self.old[oi].slots, self.new[ni].slots, strict=False):
            self.votes[oc][nc] += weight

    def best_partner(self, oc: str) -> str | None:
        c = self.votes.get(oc)
        if not c:
            return None
        top = [*c.most_common(2), ("", 0)]
        return top[0][0] if top[0][1] > top[1][1] else None

    def consistent(self, oi: int, ni: int) -> bool:
        ns = self.new[ni].slots
        for k, oc in enumerate(self.old[oi].slots):
            nc = self.best_partner(oc)
            if nc and (k >= len(ns) or ns[k] != nc):
                return False
        return True

    def free(self, oi: int, ni: int) -> bool:
        return oi not in self.partner and ni not in self.paired_new

    # 1. Anchors ------------------------------------------------------
    def anchor(self) -> None:
        """Pair rules whose fingerprint is unique in both builds."""
        old_fp = Counter(v.fingerprint for v in self.old)
        new_fp: dict[tuple, list[int]] = defaultdict(list)
        for i, nv in enumerate(self.new):
            new_fp[nv.fingerprint].append(i)
        for oi, ov in enumerate(self.old):
            if old_fp[ov.fingerprint] == 1 and len(new_fp[ov.fingerprint]) == 1:
                self.pair(oi, new_fp[ov.fingerprint][0], 3)

    # 2. Propagation --------------------------------------------------
    def align_runs(self, olds: list[int], news: list[int]) -> int:
        """Pair two ordered runs of rules by LCS on selector shape."""
        if not olds or not news or len(olds) > self.MAX_RUN or len(news) > self.MAX_RUN:
            return 0
        progress = 0
        a = [self.key_of(self.old[i]) for i in olds]
        b = [self.key_of(self.new[j]) for j in news]
        for x, y in _lcs_pairs(a, b):
            oi, ni = olds[x], news[y]
            if (
                self.free(oi, ni)
                and _similarity(self.old[oi], self.new[ni]) >= 0.34
                and self.consistent(oi, ni)
            ):
                self.pair(oi, ni, 1)
                progress += 1
        return progress

    def align_gaps(self) -> int:
        """Rules between two paired neighbours correspond, in order (both
        builds keep a module's rules in source order)."""
        progress = 0
        paired = sorted(self.partner.items())
        for (p, a), (q, b) in itertools.pairwise(paired):
            if q - p < 2 or b - a < 2:
                continue
            if self.old[p].rule.file != self.old[q].rule.file:
                continue
            if self.new[a].rule.file != self.new[b].rule.file:
                continue
            olds = [i for i in range(p + 1, q) if i not in self.partner]
            news = [j for j in range(a + 1, b) if j not in self.paired_new]
            if len(olds) <= self.MAX_GAP and len(news) <= self.MAX_GAP:
                progress += self.align_runs(olds, news)
        return progress

    def align_module(self, mod: set[str]) -> int:
        idx = sorted({i for c in mod for i in self.old_index.get(c, [])})
        if not idx or idx[-1] - idx[0] > self.MAX_RUN:
            return 0
        lo, hi = idx[0], idx[-1]
        offsets = [
            (self.partner[i] - i, self.new[self.partner[i]].rule.file)
            for i in range(lo, hi + 1)
            if i in self.partner
        ]
        if not offsets:
            return 0
        nfile = Counter(f for _, f in offsets).most_common(1)[0][0]
        ds = sorted(d for d, f in offsets if f == nfile)
        d = ds[len(ds) // 2]
        ofile = self.old[lo].rule.file
        olds = [
            i for i in range(lo, hi + 1) if i not in self.partner and self.old[i].rule.file == ofile
        ]
        start, end = max(0, lo + d - 20), min(len(self.new), hi + d + 21)
        news = [
            j
            for j in range(start, end)
            if j not in self.paired_new and self.new[j].rule.file == nfile
        ]
        return self.align_runs(olds, news)

    def align_modules(self) -> int:
        """Align each old module's rule block with the new rules at the
        offset its already-paired rules show."""
        return sum(self.align_module(mod) for mod in self.modules)

    def through_classes(self) -> int:
        """Pair rules whose selector holds already-paired classes: only new
        rules with the partners at the same positions qualify."""
        progress = 0
        for oi, ov in enumerate(self.old):
            if oi in self.partner:
                continue
            fixed = [(k, self.best_partner(oc)) for k, oc in enumerate(ov.slots)]
            fixed = [(k, nc) for k, nc in fixed if nc]
            if not fixed:
                continue
            cands = [
                ni
                for ni in self.by_key.get(self.key_of(ov), [])
                if ni not in self.paired_new
                and all(
                    k < len(self.new[ni].slots) and self.new[ni].slots[k] == nc for k, nc in fixed
                )
            ]
            if not cands:
                continue
            scored = sorted(((_similarity(ov, self.new[ni]), ni) for ni in cands), reverse=True)
            best, ni = scored[0]
            runner = scored[1][0] if len(scored) > 1 else -1.0
            if best >= 0.5 and best - runner >= 0.15:
                self.pair(oi, ni, 1)
                progress += 1
        return progress

    # 3. Resolution ---------------------------------------------------
    def resolve(self) -> dict[str, Match]:
        """One-to-one, strongest first."""
        ranked = sorted(
            ((c.most_common(1)[0][1], oc) for oc, c in self.votes.items()), reverse=True
        )
        taken: set[str] = set()
        out: dict[str, Match] = {}
        for _, oc in ranked:
            c = self.votes[oc]
            total = sum(c.values())
            for nc, n in c.most_common():
                if nc not in taken:
                    out[oc] = Match(nc, n, total)
                    taken.add(nc)
                    break
        return out

    def run(self) -> dict[str, Match]:
        self.anchor()
        for _round in range(12):
            if not (self.align_gaps() + self.align_modules() + self.through_classes()):
                break
        return self.resolve()


def match_classes(
    old_rules: list[Rule],
    new_rules: list[Rule],
    modules: list[set[str]] | None = None,
) -> dict[str, Match]:
    """Old class hash -> its new class hash, for every class both builds
    style. `modules` (each old CSS module's class hashes) lets a module's
    whole rule block be aligned once any of its rules is paired."""
    return _Matcher(old_rules, new_rules, modules or []).run()
