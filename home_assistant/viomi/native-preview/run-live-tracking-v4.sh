#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Explicit owner-run native Viomi V2->V4 UI update, not a remote executor.
# All reviewed sources SHA-pinned, Python -I, read-only preflight before apply.
set -euo pipefail
umask 077

REPO="petec999/home-iot-telemetry"
REF="e70d39652e22e0470b39c981d71726e23e59b5e8"
BASE="https://raw.githubusercontent.com/${REPO}/${REF}/home_assistant/viomi/native-preview"
DIR="$(mktemp -d /tmp/viomi-live-tracking-v4.XXXXXXXX)"
trap 'rm -rf -- "$DIR"' EXIT

for FILE in \
  install_live_tracking_v4_owner.py \
  patch_live_tracking_card.py \
  patch_live_tracking_v2.py \
  patch_live_tracking_v3.py \
  patch_live_tracking_v4.py \
  install_standard_markdown_dashboard.py
do
  curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 12 \
       --max-time 60 "$BASE/$FILE" -o "$DIR/$FILE"
done

(
  cd "$DIR"
  printf '%s  %s\n' \
    "c71bf4304b677cc4d7139a949fb6670c45c3b2ece818f61b6ef3ad64d89ffdb2" "install_live_tracking_v4_owner.py" \
    "32fc9f75fe16f07b84a769b0420b814ffc4210933afcbae2b642b95f49fde095" "patch_live_tracking_card.py" \
    "b19e72df7ca2bf173a168b3be02964715a4b4dfe5cd4b538a0bb7b9f3d525282" "patch_live_tracking_v2.py" \
    "e870a3657b151bb848529365e05e5df299d1504077432dd9b97c4b6b201e39a1" "patch_live_tracking_v3.py" \
    "9c6728fe57df597ca82d91606e7c9cfd4dc5360c3a64b2cb85a51247ac90f888" "patch_live_tracking_v4.py" \
    "e2db140ccf9456fd4a8de62eef700b4f98482c2356d8b8c78cc1eaaca0c1437b" "install_standard_markdown_dashboard.py" | sha256sum -c -
)

python3 -I "$DIR/install_live_tracking_v4_owner.py" --self-test
if [[ "${1:-}" == "--apply" ]]; then
  shift
  if [[ "$#" -ne 0 ]]; then
    echo "ERROR: Unexpected extra install arguments" >&2
    exit 2
  fi
  echo ">>> Validate installed V2 asset and Lovelace resource (no writes)"
  python3 -I "$DIR/install_live_tracking_v4_owner.py"
  echo ">>> Owner-approved V2 to V4 UI install with private backup"
  python3 -I "$DIR/install_live_tracking_v4_owner.py" --apply
else
  python3 -I "$DIR/install_live_tracking_v4_owner.py" "$@"
fi
