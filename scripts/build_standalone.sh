#!/usr/bin/env bash
# Installs the standalone Unifideck from this checkout, for this user.
#
#   ./build-plugin.sh dev standalone quick-install
#
# Needs no root and leaves the Decky plugin's files alone. The binaries and
# Python packages are the ones a plugin build has already put in bin/ and
# py_modules/. Only the app folder is written: never the library, saves,
# settings or prefixes.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="$HOME/.local/lib/unifideck/app"
MODE="${1:-dev}"
ACTION="${2:-}"

die() { echo "[ERROR] $1" >&2; exit 1; }

if [ "$ACTION" != "quick-install" ] || [ $# -gt 2 ]; then
    die "Usage: ./build-plugin.sh [dev|prod] standalone quick-install"
fi

# The compiled packages are vendored for these two versions only.
find_python() {
    local candidate
    for candidate in /usr/bin/python3.14 /usr/bin/python3.11 /usr/bin/python3; do
        [ -x "$candidate" ] || continue
        if (cd / && "$candidate" -I -c '
import sys
sys.path[:0] = [sys.argv[1] + "/_vendor", sys.argv[1]]
import aiohttp, jsonschema, multidict._multidict, rpds
' "$ROOT/py_modules" 2>/dev/null); then
            echo "$candidate"
            return
        fi
    done
    return 1
}

cd "$ROOT"
PYTHON="$(find_python)" || die "No Python 3.14 or 3.11 that can load py_modules/. Run a plugin build once to fetch the packages."
for file in main.py defaults/config.json bin/unifideck-launcher bin/legendary bin/gogdl bin/nile; do
    [ -e "$file" ] || die "$file is missing. Run a plugin build once to fetch it."
done
echo "Building the UI..."
pnpm run --silent build:standalone >/dev/null || die "The UI build failed: run 'pnpm run build:standalone' to see why."
[ -f dist-standalone/boot.js ] || die "The UI build made no boot.js."

# Replacing code under a running backend breaks it: stop it first.
systemctl --user stop unifideck.service 2>/dev/null || true

echo "Installing to $APP..."
mkdir -p "$APP"
for dir in py_modules bin defaults dist-standalone; do
    rsync -a --delete \
        --exclude='__pycache__' --exclude='.mypy_cache' --exclude='.import_linter_cache' \
        --exclude='*.url' --exclude='*.new' \
        "$dir/" "$APP/$dir/"
done
cp -p main.py package.json plugin.json LICENSE "$APP/"
if [ "$MODE" = dev ]; then
    sha="$(git rev-parse --short=8 HEAD)"
    branch="$(git rev-parse --abbrev-ref HEAD)"
    printf '{"build_id": "%s.standalone.g%s", "branch": "%s", "commit": "%s", "built_at": "%s"}\n' \
        "$branch" "$sha" "$branch" "$sha" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$APP/dev_build.json"
else
    rm -f "$APP/dev_build.json"
fi
# This Python, not the script's own first line: see find_python.
"$PYTHON" -I "$APP/bin/unifideck-host" install
echo "Status:    $APP/bin/unifideck-host status"
echo "Go back:   $APP/bin/unifideck-host switch-to-plugin"
echo "Remove:    $APP/bin/unifideck-host uninstall"
