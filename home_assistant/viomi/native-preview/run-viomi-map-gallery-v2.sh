#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Owner-operated installation of native (no custom JS) Viomi map gallery.
# Downloads two PINNED code files and verifies BOTH SHA256 before execution.
# Default: dry-run. --apply: dry-run first, then append only approved map views.
# --rollback BACKUP_FILE: exact versioned rollback if dashboard has not changed.
set -euo pipefail
umask 077

REPO="petec999/home-iot-telemetry"
REF="70cf745016f5fa315f5a40e63052303291674f7e"
BASE="https://raw.githubusercontent.com/${REPO}/${REF}/home_assistant/viomi/native-preview"
DIR="$(mktemp -d /tmp/viomi-native-map-gallery-v2.XXXXXXXX)"
trap 'rm -rf -- "$DIR"' EXIT

curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 12 --max-time 60 \
  "$BASE/install_standard_markdown_dashboard.py" \
  -o "$DIR/install_standard_markdown_dashboard.py"
curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 12 --max-time 60 \
  "$BASE/upgrade_viomi_maps_dashboard.py" \
  -o "$DIR/upgrade_viomi_maps_dashboard.py"

(
  cd "$DIR"
  printf '%s  %s\n' \
    "e2db140ccf9456fd4a8de62eef700b4f98482c2356d8b8c78cc1eaaca0c1437b" \
    "install_standard_markdown_dashboard.py" \
    "4d8af2dc93c898be284c8949f077fb527bed6f4f1611805805b444c55e252c4e" \
    "upgrade_viomi_maps_dashboard.py" | sha256sum -c -
)

if [[ "${1:-}" == "--apply" ]]; then
  shift
  echo ">>> Odczyt i walidacja dashboardu: bez zapisów"
  python3 -I "$DIR/upgrade_viomi_maps_dashboard.py" "$@"
  echo ">>> Instalacja dwóch map i pełnoekranowych podwidoków"
  python3 -I "$DIR/upgrade_viomi_maps_dashboard.py" --apply "$@"
else
  python3 -I "$DIR/upgrade_viomi_maps_dashboard.py" "$@"
fi
