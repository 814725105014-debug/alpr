#!/usr/bin/env bash
# Build the Windows setup wizard VISION-AI-Setup-<version>.exe on Linux (or WSL / macOS).
#
# Needs: bash, curl, uv, makensis (NSIS 3, e.g. `apt install nsis`), python3.12 (for byte-compiling).
# Downloads (all checked against pinned SHA-256 sums):
#   - a standalone 64-bit Windows CPython 3.12 (python-build-standalone, includes Tk),
#   - the Windows wheels of the pinned dependencies (uv.lock, CPU ONNX Runtime),
#   - the AI models (models/manifest.json), unless they are already in models/.
#
#   ./installer/build_windows.sh            # -> dist/VISION-AI-Setup-<version>.exe
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -1)"
BUILD="$ROOT/build/windows"
STAGE="$BUILD/stage"
APP="$STAGE/app"
CACHE="$BUILD/cache"
DIST="$ROOT/dist"

PY_TAG="20260718"
PY_VER="3.12.13"
PY_FILE="cpython-${PY_VER}+${PY_TAG}-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PY_TAG}/${PY_FILE/+/%2B}"
PY_SHA="0d422a1439ec308e03f47df551bc30f5994727c456e414b026d202bcda9b7c1c"
MSVC_RUNTIME="msvc-runtime==14.51.36231"

need() { command -v "$1" >/dev/null || { echo "Missing tool: $1" >&2; exit 1; }; }
need curl; need uv; need makensis; need python3.12

echo "==> VISION AI $VERSION"
rm -rf "$STAGE"
mkdir -p "$APP" "$CACHE" "$DIST" "$STAGE/art"

echo "==> Windows Python $PY_VER"
if [ ! -f "$CACHE/$PY_FILE" ]; then
  curl -fsSL -o "$CACHE/$PY_FILE.part" "$PY_URL"
  mv "$CACHE/$PY_FILE.part" "$CACHE/$PY_FILE"
fi
echo "$PY_SHA  $CACHE/$PY_FILE" | sha256sum -c --quiet
tar -xzf "$CACHE/$PY_FILE" -C "$APP"      # -> app/python
SITE="$APP/python/Lib/site-packages"
mkdir -p "$SITE"

echo "==> Dependencies (Windows wheels, pinned by uv.lock)"
uv export --frozen --extra dashboard --extra onnx --no-default-groups --no-emit-project \
  --format requirements-txt -o "$BUILD/requirements.txt" >/dev/null
uv pip install --quiet --python-platform x86_64-pc-windows-msvc --python-version 3.12 \
  --only-binary :all: --require-hashes --target "$SITE" -r "$BUILD/requirements.txt"
# The Microsoft C++ runtime that ONNX Runtime needs, placed next to python.exe.
uv pip install --quiet --python-platform x86_64-pc-windows-msvc --python-version 3.12 \
  --only-binary :all: --no-deps --target "$BUILD/msvc" "$MSVC_RUNTIME"
cp "$BUILD"/msvc/*.dll "$APP/python/"
rm -rf "$BUILD/msvc" "$SITE/bin" "$SITE/Scripts"

echo "==> VISION AI program files"
for pkg in vision_ai fast_alpr; do
  cp -r "$ROOT/$pkg" "$SITE/$pkg"
done
find "$SITE/vision_ai" "$SITE/fast_alpr" -name '__pycache__' -prune -exec rm -rf {} +
# Byte-compile once here, so the first start on a slow PC is quick. "unchecked-hash" .pyc files
# stay valid after the installer copies the files (any 3.12.x reads them).
python3.12 -m compileall -q -j 0 --invalidation-mode unchecked-hash "$APP/python/Lib" >/dev/null

echo "==> AI models"
uv run --frozen --extra dashboard --extra onnx --no-default-groups python -m vision_ai models download
uv run --frozen --extra dashboard --extra onnx --no-default-groups python -m vision_ai models verify
mkdir -p "$APP/models"
cp -r "$ROOT"/models/* "$APP/models/"

echo "==> Licences and guide"
{
  cat "$ROOT/LICENSE"
  printf '\n\nVISION AI campus gate system: built on fast-alpr (MIT, above).\n'
  printf 'Third-party components bundled with this installer and their licences are listed in\n'
  printf 'THIRD-PARTY-NOTICES.txt in the installation folder.\n'
} > "$STAGE/LICENSE.txt"
cp "$STAGE/LICENSE.txt" "$APP/LICENSE.txt"
python3.12 "$ROOT/installer/notices.py" "$SITE" "$APP/models/manifest.json" > "$APP/THIRD-PARTY-NOTICES.txt"
sed 's/$/\r/' "$ROOT/installer/START-HERE.txt" > "$APP/START-HERE.txt"

echo "==> Wizard pictures"
uv run --no-project --quiet --with pillow --with cairosvg \
  python "$ROOT/installer/make_art.py" "$ROOT/vision_ai/static" "$STAGE/art"
cp "$ROOT/vision_ai/static/vision-ai.ico" "$STAGE/art/vision-ai.ico"

echo "==> Setup wizard"
SIZE_KB="$(du -sk "$APP" | cut -f1)"
OUT="$DIST/VISION-AI-Setup-$VERSION.exe"
makensis -V2 -DVERSION="$VERSION" -DSTAGE="$STAGE" -DOUTFILE="$OUT" -DSIZE_KB="$SIZE_KB" \
  "$ROOT/installer/vision_ai.nsi"
(cd "$DIST" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")
echo "==> Done: $OUT ($(du -h "$OUT" | cut -f1))"
cat "$OUT.sha256"
