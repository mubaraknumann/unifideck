#!/bin/sh
# Installs, updates or removes the Unifideck app. No root needed.
#
#   curl -fsSL https://raw.githubusercontent.com/mubaraknumann/unifideck/main/install.sh | sh
#
# With the app already there it asks what to do. Without questions:
#   ... | sh -s -- --uninstall --keep-data
#   ... | sh -s -- --uninstall --delete-data [--delete-games [--delete-saves]]
#
# This script knows no version: it asks GitHub for the newest release that
# carries the app. Everything goes to ~/.local/lib/unifideck/app. Games, saves,
# settings and sign-ins live elsewhere. Installing and updating never touch them.
#
# By hand: download the package from the release page, extract it and run the
# install.sh inside. It installs the copy next to it, without the internet.
#
# To try a version before its release:  ... | sh -s -- --preview
# For one version, newer or older:     ... | sh -s -- --version 0.8.3
#
# For a build from this repo:  --file PACKAGE.tar.xz  or  --from-dir FOLDER
set -eu

REPO="mubaraknumann/unifideck"
# Tests point this at a local server.
RELEASES="${UNIFIDECK_RELEASES_URL:-https://api.github.com/repos/$REPO/releases?per_page=30}"
LIB="$HOME/.local/lib/unifideck"
APP="$LIB/app"
OLD="$LIB/app.old"
SERVICE="unifideck.service"
UNIT="$HOME/.config/systemd/user/$SERVICE"
DATA=""
WORK=""
PREVIEW="no"
VERSION=""

# Set when Unifideck runs this: it reads there how far we are.
STATUS="${UNIFIDECK_STATUS:-}"
STATE=""

report() {
    STATE="$1"
    [ -n "$STATUS" ] || return 0
    printf '%s\n%s\n' "$1" "${2:-}" >"$STATUS.new" && mv "$STATUS.new" "$STATUS" || true
}

say() { printf '%s\n' "$1"; }
die() {
    report failed "$1"
    printf 'Unifideck was not installed: %s\n' "$1" >&2
    exit 1
}

cleanup() {
    case "$STATE" in
        done | failed) ;;
        *) report failed "it was interrupted." ;;
    esac
    # Only ever the folder mktemp made for this run.
    case "$WORK" in
        "$LIB"/.install.*) rm -rf -- "$WORK" ;;
    esac
}

steam_folder() {
    for folder in "$HOME/.steam/steam" "$HOME/.local/share/Steam"; do
        if [ -d "$folder/steamui" ]; then
            printf '%s' "$folder"
            return 0
        fi
    done
    return 1
}

check_device() {
    [ "$(id -u)" -ne 0 ] || die "run this as your own user, without sudo."
    [ "$(uname -m)" = "x86_64" ] || die "this device is not supported yet ($(uname -m))."
    for tool in python3 tar xz systemctl; do
        command -v "$tool" >/dev/null 2>&1 || die "$tool is missing. Install it and try again."
    done
    if ! steam="$(steam_folder)"; then
        if [ -d "$HOME/.var/app/com.valvesoftware.Steam" ]; then
            die "the Flatpak version of Steam is not supported."
        fi
        die "Steam was not found. Start Steam once, then try again."
    fi
    # Steam's newer interface comes as many small files named chunk~*.
    if [ "$(find "$steam/steamui/" -maxdepth 1 -name 'chunk~*.js' | wc -l)" -lt 20 ]; then
        die "Steam is out of date. Update Steam, then try again."
    fi
    plugin="$HOME/homebrew/plugins/Unifideck"
    if [ -f "$plugin/main.py" ] && [ ! -f "$plugin/py_modules/unifideck/core/active_host.py" ]; then
        die "the Unifideck Decky plugin is too old. Update it in its settings, then try again."
    fi
}

# Prints "URL SHA256 VERSION" of the newest release that carries the app.
# PREVIEW=yes takes previews as well. VERSION takes that one only.
find_release() {
    python3 -I -c '
import json, re, sys
preview, wanted = sys.argv[2] == "yes", sys.argv[3]
for release in json.load(open(sys.argv[1], encoding="utf-8")):
    if release.get("draft") or (release.get("prerelease") and not preview and not wanted):
        continue
    for asset in release.get("assets", []):
        found = re.fullmatch(r"unifideck\.app\.v([\w.]+)\.tar\.xz", asset.get("name", ""))
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", asset.get("digest") or "")
        if found and digest and wanted in ("", found[1]):
            note = " (preview)" if release.get("prerelease") else ""
            print(asset["browser_download_url"], digest[1], found[1] + note)
            sys.exit()
sys.exit(1)
' "$1" "$PREVIEW" "$VERSION"
}

download() {
    command -v curl >/dev/null 2>&1 || die "curl is missing. Install it and try again."
    # Only over an encrypted connection. Tests use file:.
    curl --proto '=https,file' -fsSL --retry 3 -o "$WORK/releases.json" "$RELEASES" ||
        die "GitHub could not be reached. Check your connection and try again."
    if ! found="$(find_release "$WORK/releases.json")"; then
        [ -z "$VERSION" ] || die "there is no Unifideck app $VERSION."
        die "no release has the Unifideck app yet."
    fi
    url="${found%% *}"
    rest="${found#* }"
    report downloading
    say "Downloading Unifideck ${rest#* }..."
    curl --proto '=https,file' -fL --retry 3 --progress-bar -o "$WORK/package.tar.xz" "$url" ||
        die "the download failed. Try again."
    check_sum "$WORK/package.tar.xz" "${rest%% *}"
    unpack "$WORK/package.tar.xz"
}

# The app next to this script, when it runs from an extracted package.
extracted_package() {
    [ -f "$0" ] || return 1
    here="$(cd "$(dirname "$0")" && pwd)"
    [ -f "$here/app/bin/unifideck-host" ] || return 1
    printf '%s' "$here/app"
}

check_sum() {
    printf '%s  %s\n' "$2" "$1" | sha256sum -c --quiet - >/dev/null 2>&1 ||
        die "the package is damaged. Try again."
}

unpack() {
    # Nothing may land outside the folder it is unpacked in.
    if tar -tf "$1" | grep -qE '^/|(^|/)\.\.(/|$)' || tar -tf "$1" | grep -qvE '^unifideck-app(/|$)'; then
        die "the package is not a Unifideck package."
    fi
    tar -xJf "$1" -C "$WORK" || die "the package could not be unpacked. Is the disk full?"
}

# A game's launcher stays until the game ends, then uploads its saves. It
# needs the app's files for that.
check_no_game() {
    if pgrep -u "$(id -u)" -f "$APP/bin/unifideck-launcher" >/dev/null 2>&1; then
        die "a game is running. Close it and try again."
    fi
}

# The app brings its own Python. The system's are for a device where that one
# does not run; the compiled parts are made for these two versions.
find_python() {
    for candidate in "$1/python/bin/python3.14" /usr/bin/python3.14 /usr/bin/python3.11 /usr/bin/python3; do
        [ -x "$candidate" ] || continue
        if (cd / && "$candidate" -I -B -c '
import sys
sys.path[:0] = [sys.argv[1] + "/_vendor", sys.argv[1]]
import aiohttp, jsonschema, multidict._multidict, rpds
' "$1/py_modules") >/dev/null 2>&1; then
            printf '%s' "$candidate"
            return 0
        fi
    done
    return 1
}

put_back() {
    [ ! -e "$APP" ] || mv "$APP" "$WORK/failed"
    if [ ! -d "$OLD" ]; then
        systemctl --user disable "$SERVICE" >/dev/null 2>&1 || true
        rm -f -- "$UNIT"
        return 0
    fi
    mv "$OLD" "$APP"
    # The service still names the new version's Python: register it again.
    if ! python="$(find_python "$APP")" || ! "$python" -I "$APP/bin/unifideck-host" install >/dev/null 2>&1; then
        systemctl --user start "$SERVICE" >/dev/null 2>&1 || true
    fi
    say "The version you had is back."
}

# Swap the new folder in, and the old one back if it does not start.
activate() {
    new="$WORK/unifideck-app/app"
    for part in main.py bin/unifideck-host bin/unifideck-launcher dist-standalone/boot.js; do
        [ -f "$new/$part" ] || die "the package is incomplete ($part)."
    done
    report installing
    find_python "$new" >/dev/null || die "its Python does not run on this system."

    check_no_game
    systemctl --user stop "$SERVICE" >/dev/null 2>&1 || true
    if [ -d "$OLD" ]; then
        # Left by an install that was cut short. It counts only without an app.
        if [ -d "$APP" ]; then mv "$OLD" "$WORK/leftover"; fi
    fi
    [ ! -d "$APP" ] || mv "$APP" "$OLD"
    if ! mv "$new" "$APP"; then
        put_back
        die "the files could not be put in place."
    fi
    if ! python="$(find_python "$APP")" || ! "$python" -I "$APP/bin/unifideck-host" install; then
        put_back
        die "it did not start."
    fi
    [ ! -d "$OLD" ] || mv "$OLD" "$WORK/old"
}

# Questions go to the terminal: with "curl | sh" the input is the script.
can_ask() { (: </dev/tty) 2>/dev/null; }

ask() {
    printf '%s ' "$1" >/dev/tty
    read -r answer </dev/tty || answer=""
}

yes_to() {
    ask "$1 [y/N]"
    case "$answer" in [Yy]*) return 0 ;; *) return 1 ;; esac
}

# Sets DATA to the options for the app's own uninstaller.
ask_what_to_delete() {
    say "This deletes Unifideck's shortcuts, artwork, sign-ins and cached data."
    DATA="--delete-data"
    if yes_to "Delete your installed games as well?"; then
        DATA="$DATA --delete-games"
        say "Saves that are not in a store's cloud are lost for good if you delete them."
        if yes_to "Delete Proton files and saves as well?"; then
            DATA="$DATA --delete-saves"
        fi
    fi
    yes_to "Uninstall and delete this now?" || { say "Nothing was changed."; exit 0; }
}

uninstall() {
    if [ -f "$APP/bin/unifideck-host" ] && python="$(find_python "$APP")"; then
        # Unquoted on purpose: DATA holds several options.
        # shellcheck disable=SC2086
        "$python" -I "$APP/bin/unifideck-host" uninstall $DATA && return 0
        say "The app's own uninstaller failed. Removing its files instead."
    elif [ ! -d "$APP" ] && [ ! -f "$UNIT" ]; then
        say "The Unifideck app is not installed."
        return 0
    fi
    # Works on a half-deleted app too.
    systemctl --user disable --now "$SERVICE" >/dev/null 2>&1 || true
    rm -f -- "$UNIT"
    systemctl --user daemon-reload >/dev/null 2>&1 || true
    rm -rf -- "${LIB:?}/app"
    say "The Unifideck app is removed."
    [ "$DATA" = "--keep-data" ] || say "Its data is still in ~/.local/share/unifideck."
}

menu() {
    say "The Unifideck app is installed. What do you want to do?"
    say "  1) Update or repair"
    say "  2) Uninstall, keep my data"
    say "  3) Uninstall, delete my data"
    say "  4) Nothing"
    ask "Type a number:"
    case "$answer" in
        1) return 0 ;;
        2) DATA="--keep-data" ;;
        3) ask_what_to_delete ;;
        *) say "Nothing was changed."; exit 0 ;;
    esac
    uninstall
    exit 0
}

uninstall_options() {
    DATA=""
    for option in "$@"; do
        case "$option" in
            --keep-data | --delete-data | --delete-games | --delete-saves) DATA="$DATA $option" ;;
            *) die "unknown option $option." ;;
        esac
    done
    DATA="${DATA# }"
    [ -z "$DATA" ] || return 0
    DATA="--keep-data"
    if can_ask && ! yes_to "Keep your Unifideck data?"; then
        ask_what_to_delete
    fi
}

main() {
    source="release"
    path=""
    case "${1:-}" in
        "")
            if beside="$(extracted_package)"; then
                source="--from-dir"
                path="$beside"
            fi
            if [ -d "$APP" ] && can_ask; then menu; fi
            ;;
        --uninstall)
            shift
            uninstall_options "$@"
            uninstall
            exit 0
            ;;
        --preview) PREVIEW="yes" ;;
        --version)
            VERSION="${2:-}"
            [ -n "$VERSION" ] || die "--version needs a version, for example 0.8.3."
            ;;
        --file | --from-dir)
            source="$1"
            path="${2:-}"
            [ -e "$path" ] || die "$path was not found."
            ;;
        *) die "unknown option $1. Use --preview, --version, --uninstall, --file or --from-dir." ;;
    esac

    check_device
    check_no_game
    mkdir -p "$LIB"
    WORK="$(mktemp -d "$LIB/.install.XXXXXX")"
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM

    case "$source" in
        release) download ;;
        --file)
            [ -f "$path.sha256" ] || die "$path.sha256 was not found."
            check_sum "$path" "$(cut -d' ' -f1 "$path.sha256")"
            unpack "$path"
            ;;
        --from-dir)
            say "Copying the files..."
            mkdir "$WORK/unifideck-app"
            cp -a "$path" "$WORK/unifideck-app/app" || die "the files could not be copied. Is the disk full?"
            ;;
    esac
    activate
    report "done"
    say ""
    say "Done. Unifideck has its own tab in Steam's Quick Access menu."
}

# Last line on purpose: a download that was cut short runs nothing.
main "$@"
