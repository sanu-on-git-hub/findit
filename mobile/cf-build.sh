#!/usr/bin/env bash
set -euo pipefail

# Build Findit Flutter Web app for Cloudflare Workers Static Assets
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

FLUTTER_DIR="/tmp/flutter"
if ! command -v flutter >/dev/null 2>&1; then
  if [ ! -d "$FLUTTER_DIR" ]; then
    git clone --depth 1 -b stable https://github.com/flutter/flutter.git "$FLUTTER_DIR"
  fi
  export PATH="$FLUTTER_DIR/bin:$PATH"
fi

git config --global --add safe.directory "$FLUTTER_DIR" || true
flutter config --no-analytics
flutter --version
flutter pub get

API_URL="${API_BASE_URL:-http://127.0.0.1:8000/api/v1}"
flutter build web --release --dart-define="API_BASE_URL=${API_URL}"
