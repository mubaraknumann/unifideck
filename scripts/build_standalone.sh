#!/usr/bin/env bash
# Builds the Unifideck app from this checkout.
#
#   ./build-plugin.sh dev app quick-install    install it on this device
#   ./build-plugin.sh prod app package         make the release files in out/
#
# Needs no root and leaves the Unifideck Decky plugin's files alone. The
# binaries and Python packages are the ones a plugin build has already put in
# bin/ and py_modules/. Installing goes through install.sh, the script users
# run, so every test install tests that as well.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="${1:-dev}"
ACTION="${2:-}"

# The app's own Python: a system update can take the system's away. Games do
# not use it. To update: a 3.14 release, as the compiled packages are for 3.14.
PYTHON_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.14.11%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
PYTHON_SHA256="af8720bd1e0d71d84f3da6cbf0d8ac93fc1bc381e868f173c880a3f134bd0b19"

die() { echo "[ERROR] $1" >&2; exit 1; }

# Downloads it once into .cache, and puts what the app needs of it in "$1".
add_python() {
    local archive="$ROOT/.cache/app-python/$PYTHON_SHA256.tar.gz"
    if [ ! -f "$archive" ]; then
        echo "Downloading Python..."
        mkdir -p "$(dirname "$archive")"
        curl -fsSL --retry 3 -o "$archive.new" "$PYTHON_URL" || die "Python could not be downloaded."
        mv "$archive.new" "$archive"
    fi
    echo "$PYTHON_SHA256  $archive" | sha256sum -c --quiet - || die "$archive is damaged. Delete it and try again."
    mkdir -p "$1"
    tar -xzf "$archive" -C "$1" --strip-components=1 --no-same-owner \
        --exclude='*/site-packages/*' --exclude='*/ensurepip' --exclude='*/idlelib' \
        --exclude='*/tkinter' --exclude='*/turtledemo' --exclude='*/pydoc_data' \
        --exclude='*/config-3.14-*' --exclude='*/_tkinter*' \
        python/bin/python3.14 python/lib/python3.14
}

case "$ACTION" in
    quick-install | package) [ $# -eq 2 ] || ACTION="" ;;
    *) ACTION="" ;;
esac
[ -n "$ACTION" ] || die "Usage: ./build-plugin.sh [dev|prod] app <quick-install|package>"

cd "$ROOT"
for file in main.py defaults/config.json install.sh bin/unifideck-launcher \
            bin/legendary bin/gogdl bin/nile bin/comet bin/butler/butler bin/winetricks \
            bin/cabextract/cabextract py_modules/aiohttp py_modules/rpds; do
    [ -e "$file" ] || die "$file is missing. Run './build-plugin.sh deps' to fetch it."
done
if [ ! -x bin/maxima-cli ]; then
    [ "$MODE" = dev ] || [ "${ALLOW_NO_EA:-}" = 1 ] ||
        die "bin/maxima-cli is missing, so EA games would not work. Build it, or set ALLOW_NO_EA=1."
    echo "[WARN] bin/maxima-cli is missing: EA games will not work in this build."
fi

VERSION="$(python3 -I -c 'import json; print(json.load(open("package.json"))["version"])')"
SHA="$(git rev-parse --short=8 HEAD)"
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [ "$MODE" = prod ]; then
    LABEL="v$VERSION"
else
    LABEL="v$VERSION.dev.g$SHA"
fi

echo "Building the UI..."
pnpm run --silent build:standalone >/dev/null 2>&1 ||
    die "The UI build failed: run 'pnpm run build:standalone' to see why."
[ -f dist-standalone/boot.js ] || die "The UI build made no boot.js."

STAGE="$(mktemp -d "${TMPDIR:-/var/tmp}/unifideck-app.XXXXXX")"
trap 'rm -rf -- "${STAGE:?}"' EXIT
APP="$STAGE/unifideck-app/app"
mkdir -p "$APP"
# Came along with the Python packages. Only building packages needs them, and
# the scripts in py_modules/bin carry the path of this checkout.
BUILD_TOOLS=()
for name in bin pip setuptools pkg_resources _distutils_hack wheel distutils-precedence.pth \
            'pip-*.dist-info' 'setuptools-*.dist-info' 'wheel-*.dist-info' \
            jsonschema/tests jsonschema_specifications/tests; do
    BUILD_TOOLS+=("--exclude=/py_modules/$name")
done
for dir in py_modules bin defaults dist-standalone; do
    rsync -a \
        --exclude='__pycache__' --exclude='.mypy_cache' --exclude='.import_linter_cache' \
        --exclude='*.url' --exclude='*.new' \
        "${BUILD_TOOLS[@]}" \
        "$dir" "$APP/"
done
add_python "$APP/python"
# For updates from inside the app.
cp -p install.sh "$APP/"
cp -p main.py package.json plugin.json LICENSE "$APP/"
if [ "$MODE" = dev ]; then
    printf '{"build_id": "%s", "branch": "%s", "commit": "%s", "built_at": "%s"}\n' \
        "${LABEL#v}" "$BRANCH" "$SHA" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$APP/dev_build.json"
fi
# The checkout's own modes differ per machine.
chmod -R u+rwX,go+rX,go-w "$APP"

if [ "$ACTION" = quick-install ]; then
    sh install.sh --from-dir "$APP"
    HOST="$HOME/.local/lib/unifideck/app/bin/unifideck-host"
    echo "Status:    $HOST status"
    echo "Remove:    $HOST uninstall"
    exit 0
fi

mkdir -p out
PACKAGE="unifideck.app.$LABEL.tar.xz"
echo "Packing out/$PACKAGE..."
cp -p install.sh "$STAGE/unifideck-app/"
chmod 755 "$STAGE/unifideck-app/install.sh"
tar -C "$STAGE" --sort=name --owner=0 --group=0 --numeric-owner -cf - unifideck-app | xz -T0 -6 > "out/$PACKAGE"
(cd out && sha256sum "$PACKAGE" > "$PACKAGE.sha256")
cp install.sh "scripts/Install Unifideck.desktop" out/
echo "Size:      $(du -h "out/$PACKAGE" | cut -f1)"
echo "Try it:    sh out/install.sh --file out/$PACKAGE"
echo "Release:   attach $PACKAGE. install.sh and the desktop file are optional extras."
