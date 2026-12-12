#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# SHA-pinned, single-purpose owner-installed Viomi native Lovelace layout V3.
# NO robot commands, no JS modifications, no MQTT publishes, no map file writes.
set -euo pipefail
umask 077

REPO="petec999/home-iot-telemetry"
REF="3d9ec944e906e9e3c67f8bd827a7566f5b2ade29"
BASE="https://raw.githubusercontent.com/${REPO}/${REF}/home_assistant/viomi/native-preview"
DIR="$(mktemp -d /tmp/viomi-layout-v3.XXXXXXXX)"
trap 'rm -rf -- "$DIR"' EXIT

for FILE in upgrade_viomi_layout_v3.py upgrade_viomi_maps_dashboard.py install_standard_markdown_dashboard.py; do
    curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 12 --max-time 60 \
      "$BASE/$FILE" -o "$DIR/$FILE"
done
(
  cd "$DIR"
  printf '%s  %s\n' \
    "b9d2a9eef036d2f04e9520dd7aef82f84ad3d18eb82b827fe74c364c3c6c1ac3" "upgrade_viomi_layout_v3.py" \
    "2aa2027c8c1b09e4141cafc77acaa2b014033163c98a89c4efd55aa75c051601" "upgrade_viomi_maps_dashboard.py" \
    "e2db140ccf9456fd4a8de62eef700b4f98482c2356d8b8c78cc1eaaca0c1437b" "install_standard_markdown_dashboard.py" | sha256sum -c -
)
python3 -I "$DIR/upgrade_viomi_layout_v3.py" --self-test

if [[ "${1:-}" == "--apply" ]]; then
    shift
    echo ">>> Kontrola zgodności obecnego dashboardu V2 (bez zapisu)"
    python3 -I "$DIR/upgrade_viomi_layout_v3.py"
    echo ">>> Bezpieczna aktualizacja V2 -> V3 z backupem i weryfikacją"
    python3 -I "$DIR/upgrade_viomi_layout_v3.py" --apply
else
    python3 -I "$DIR/upgrade_viomi_layout_v3.py" "$@"
fi
