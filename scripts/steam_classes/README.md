# Steam class tables

Vite builds of Steam's UI (beta, from late 2026) erased the readable names
of most CSS-module classes from the JavaScript. Our native game page wears
Steam's own classes (`GameDescription`, `FeaturesList`, …), so it needs
those names. These scripts recover them, per Steam UI build, and record
every class found.

## How it works

1. **Old names.** The last webpack build of Steam's UI still exported every
   CSS module with its readable keys (`GameDescription: "_3GkV1…"`).
   SteamTracking keeps that build in its history.
2. **Rule matching** (`matcher.py`). Both builds come from the same
   stylesheets, so every class keeps the same rules in the same order. The
   matcher anchors on rules unique in both builds, then aligns each module's
   rule block in order and follows selectors through already-paired
   classes. It compares property families, so longhands the new build
   merges (`border-*-radius` → `border-radius`) still match.
3. **Exact names.** Readable names the new build still exposes are used
   verbatim. They are also the accuracy check: on CL 11272995 the matcher
   scores **100% precision** against 1,449 of them, and 94% recall on classes
   that have CSS rules.
4. **Decky's tables** (`extract_decky_classdata.py`). Decky Loader hand-builds
   26 maps per Steam build. They are merged in as their own modules, and they
   fill keys our matcher cannot see. Some Decky values carry two classes
   (`"A B"`). The second class is a CSS-modules `composes:` partner. The
   shipped files never link a class to the class it composes, so rule
   matching cannot find these partners.

## Outputs

| File                                                                | What                                                                                                                                                                                               |
| ------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `tables/<changelist>.json`                                          | **The record.** Every key of every module, with its evidence: `exact`, `css` (votes and confidence), `decky`, `decky-fill`, `value` (a CSS value such as `800ms`), or `unmatched` (old hash kept). |
| `src/lib/steam-bridge/steam-modules/class-tables/<changelist>.json` | The runtime table the plugin ships: confident entries only, compact.                                                                                                                               |
| `src/lib/steam-bridge/steam-modules/class-tables/index.ts`          | Generated. Registers every runtime table.                                                                                                                                                          |
| `decky_classdata.json`                                              | Decky's tables, as extracted.                                                                                                                                                                      |

At runtime, `findClassMap` (src/lib/steam-bridge/steam-modules) reads
sources in this order: Steam's own scope maps, then our table for the
running build, then Decky's live tables. "Our table for the running build"
means the newest table at or below `window.CLSTAMP`.

## When Steam ships a new UI build

```bash
# 1. The last webpack-era steamui (once; ~110 MB, keep it off /tmp):
mkdir -p ~/feasibility-scratch/steamtracking/old && cd $_
git init -q && git remote add origin https://github.com/SteamTracking/SteamTracking.git
git sparse-checkout set ClientExtracted/steamui
git fetch -q --depth 1 --filter=blob:none origin 7857b7d4634423f6343942d07bf53ff6913a8b75
git checkout -q FETCH_HEAD

# 2. Decky's tables, from the running loader:
python3 scripts/steam_classes/extract_decky_classdata.py

# 3. The table for the installed build, and its accuracy:
OLD=~/feasibility-scratch/steamtracking/old/ClientExtracted/steamui
python3 scripts/steam_classes/build_table.py "$OLD" ~/.local/share/Steam/steamui
python3 scripts/steam_classes/evaluate.py "$OLD" ~/.local/share/Steam/steamui
```

`evaluate.py` must report `wrong: 0`. A wrong match means two classes
share identical rules in the same place, so look at its examples before
shipping the table. The old build stays the same: always match from the
last webpack build to the new one.
