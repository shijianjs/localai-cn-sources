#!/usr/bin/env bash
# Build the LocalAI CN Sources add-on: UI bundle, Linux/amd64 executable, zip.
#
# Usage (from this repository root):
#   bash scripts/build_addon.sh
#   LOCALAI_SRC=/path/to/LocalAI bash scripts/build_addon.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ADDON="$ROOT/addons/cn-sources"
LOCALAI_SRC="${LOCALAI_SRC:-S:/workspace/github/mudler/LocalAI}"
PYTHON="${PYTHON:-python}"

if [ ! -d "$ADDON/ui/node_modules" ]; then
  echo "==> install UI dependencies"
  (cd "$ADDON/ui" && npm install --no-audit --no-fund)
fi

echo "==> build UI bundle"
node "$ADDON/ui/build.mjs"

echo "==> build Go executable (Linux/amd64)"
# MSYS (Git Bash on Windows) hands Docker POSIX paths unless converted back to
# mixed Windows form; cygpath -m does that and is a no-op elsewhere.
win_path() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s' "$1"; fi; }
LOCALAI_SRC_WIN="$(win_path "$LOCALAI_SRC")"
ADDON_WIN="$(win_path "$ADDON")"
MSYS_NO_PATHCONV=1 docker build \
  --build-context "localai=$LOCALAI_SRC_WIN" \
  -f "$ADDON_WIN/Dockerfile" \
  --output "type=local,dest=$ADDON_WIN/dist" \
  "$ADDON_WIN"

echo "==> package zip"
"$PYTHON" "$ROOT/scripts/package_addon.py"
