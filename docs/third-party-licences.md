# Licences of what Unifideck ships

Unifideck itself is GPL-3.0-or-later ([LICENSE](../LICENSE)). Its packages also carry the parts below, unchanged unless it says so. Last checked 2027-01-02.

When you add or update a part, change its row. A GPL or LGPL part needs its exact source to be available for as long as we ship it.

## Programs in `bin/`

| Part | Licence | Source |
|---|---|---|
| legendary (Epic) | GPL-3.0 | <https://github.com/Heroic-Games-Launcher/legendary> |
| gogdl (GOG) | GPL-3.0 | <https://github.com/Heroic-Games-Launcher/heroic-gogdl> |
| nile (Amazon) | GPL-3.0 | <https://github.com/imLinguin/nile> |
| comet (GOG online) | Apache-2.0 | <https://github.com/imLinguin/comet> |
| butler (itch.io) | MIT | <https://github.com/itchio/butler> |
| 7-Zip libraries, next to butler | LGPL-2.1, part under the unRAR restriction | <https://www.7-zip.org> |
| winetricks | LGPL-2.1-or-later | <https://github.com/Winetricks/winetricks> |
| cabextract | GPL-3.0-or-later | <https://www.cabextract.org.uk>, built by Arch Linux |
| umu-launcher | GPL-3.0 | <https://github.com/Open-Wine-Components/umu-launcher> |
| maxima-cli (EA) | GPL-3.0, **changed by us** | **Our changes are not public yet** |
| `EpicGamesLauncher.exe` | **Not established** | From Heroic Games Launcher |
| `stubs/GalaxyCommunication.exe` | **Not established** | Not recorded |

The exact versions are pinned in `package.json` (`remote_binary`) and `build-plugin.sh`.

## Python packages in `py_modules/`

| Licence | Packages |
|---|---|
| GPL-3.0-or-later | legendary-gl |
| MPL-2.0 | certifi |
| Apache-2.0, or a choice that includes it | aiofiles, aiohttp (also MIT), aiosignal, cryptography, frozenlist, multidict, packaging, propcache, requests, yarl |
| MIT or MIT-0 | attrs, cffi, charset-normalizer, jsonschema, jsonschema-specifications, python-steamgriddb, referencing, rpds-py, urllib3, vdf |
| BSD-3-Clause | idna, pycparser, websockets |
| PSF-2.0 | aiohappyeyeballs, typing-extensions |
| Unlicense | filelock |

Each package's own licence text is in its `*.dist-info` folder.

## In the interface

| Part | Licence | Source |
|---|---|---|
| `@decky/ui`, `@decky/api` | LGPL-2.1 | <https://github.com/SteamDeckHomebrew/decky-frontend-lib> |
| i18next, react-i18next, react-icons | MIT | Their npm pages |

## Open points

1. **maxima-cli.** It is built from a GPL-3.0 project with our changes. Whoever gets the program has a right to the source of exactly that version, so the repository has to be public, or the source attached to each release.
2. **The two `.exe` stubs.** Find the repository and licence each came from, and write them down here.
