#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# OWNER-OPERATED / MANUAL Home Assistant Advanced SSH & Web Terminal workflow.
# NOT for maintenance_bridge remote execution. Never handle HA credentials.
#
# Exactly two persistent changes after explicit --apply:
#  1. Create (or verify identical) one private K11 diagnostic mask PNG in Media.
#  2. Replace only the Viomi visual editor JS after verified mask readback.
#
# Existing V4 card, archive PNGs, floor-control and robot are never touched.
set -euo pipefail
umask 077

if [[ "$#" -ne 1 || "$1" != "--apply" ]]; then
  printf '%s\n' "No changes made. Usage: bash owner_install_k11.sh --apply"
  exit 2
fi
command -v curl >/dev/null
command -v sha256sum >/dev/null
command -v python3 >/dev/null
command -v mktemp >/dev/null

readonly REF="cb020894b0a6220c51fb9fd63c213dcb32a27fbf"
readonly BASE="https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview"
readonly EDITOR="/config/www/viomi/viomi-visual-editor.js"
readonly OLD_EDITOR_SHA="748ad81ef20c3b79b0f8a3850178050086d48b3950ccc4304d36fb1d1044509a"
readonly NEW_EDITOR_SHA="1006cd13282973853ad8df6944c1b0466504d62a27eddf3c91f8891b5727a82e"
readonly V4="/config/www/viomi/viomi-room-map.js"
readonly V4_SHA="d55bcc0a5544ceed57aac2a3b722a165329aa27eb177fcfb518a3c031b76a198"
readonly MASK="/media/viomi-native-preview/saved-parter-native-mask-6eadf6f077fa1939.png"
readonly MASK_SHA="af02238508275650885c86701601899d7f1e03f50c46e5e756bc26e855fa640c"

# Before doing any work, confirm both installed JS files are exactly known.
[[ -d "/config/www/viomi" && ! -L "/config/www/viomi" ]]
[[ -f "$EDITOR" && ! -L "$EDITOR" && -f "$V4" && ! -L "$V4" ]]
[[ "$(stat -c %h "$EDITOR")" == "1" && "$(stat -c %h "$V4")" == "1" ]]
printf '%s  %s\n' "$V4_SHA" "$V4" | sha256sum -c -
ACTUAL_EDITOR_SHA="$(sha256sum "$EDITOR" | cut -d' ' -f1)"
if [[ "$ACTUAL_EDITOR_SHA" != "$OLD_EDITOR_SHA" && "$ACTUAL_EDITOR_SHA" != "$NEW_EDITOR_SHA" ]]; then
  printf '%s\n' "STOP: The existing editor differs from both reviewed versions." >&2
  exit 3
fi

WORK="$(mktemp -d /tmp/viomi-k11-owner.XXXXXXXX)"
NEXT=""
cleanup(){
  if [[ -n "$NEXT" && -f "$NEXT" && ! -L "$NEXT" ]]; then rm -f -- "$NEXT"; fi
  if [[ "$WORK" == /tmp/viomi-k11-owner.* && -d "$WORK" ]]; then
    rm -rf -- "$WORK"
  fi
}
trap cleanup EXIT

fetch_pinned(){
  local path="$1" name="$2" expected="$3"
  curl --fail --silent --show-error --location --retry 2 --max-time 45 \
    "$BASE/$path" --output "$WORK/$name"
  printf '%s  %s\n' "$expected" "$WORK/$name" | sha256sum -c - >/dev/null
}
fetch_pinned "visual-editor/publish_parter_native_mask.py" \
  "publish_parter_native_mask.py" \
  "4d5d2c3700a15c0b0f6944f4807c19adac8e6c4b0e768d6c7fd8a190b93bcdc6"
fetch_pinned "export_native_masks.py" \
  "export_native_masks.py" \
  "040c9dcdd79916c82ea746cdd068c0b048dd75c4bf7ea9cec7594ede42039403"
fetch_pinned "native_room_diagnostics.py" \
  "native_room_diagnostics.py" \
  "6434a3b6014c1f58a1bfe093c24525ad79af548fd7f74ae6fd102f54ad2224f4"
fetch_pinned "unassigned_regions.py" \
  "unassigned_regions.py" \
  "8c2cabb6d1eb628021fd748af4388c433b4a5248fb3cbc84d98f84cc315d77c2"
fetch_pinned "label_room_review.py" \
  "label_room_review.py" \
  "43665031b9fbeca9908113892b59700fe84c526b2acfe8ce7f38d215eafbbb0d"
fetch_pinned "manual_area_names.py" \
  "manual_area_names.py" \
  "1fe960cd915e507dccd89945f55cfd97f82338858d0707e4ff2c7715a615bd9a"
fetch_pinned "private_named_preview.py" \
  "private_named_preview.py" \
  "c8b4adac3168267a66ccd45abed3fd66443bf1df8dcd36f514ce54326504b3a3"
fetch_pinned "visual-editor/viomi_visual_editor.js" \
  "viomi_visual_editor.js" "$NEW_EDITOR_SHA"

# All downloaded inputs are immutable, hash-verified code.
# This publisher independently regenerates and checks the named PNG bytes,
# native-grid SHA, final mask SHA, dimensions and five K/U labels.
printf '%s\n' "STEP 1/2: verifying archive and creating one private mask (if absent)."
(
  cd "$WORK"
  python3 publish_parter_native_mask.py
)

# Avoid relying only on the publisher's success: read final PNG back from disk.
[[ -f "$MASK" && ! -L "$MASK" && "$(stat -c %h "$MASK")" == "1" ]]
printf '%s  %s\n' "$MASK_SHA" "$MASK" | sha256sum -c -

# Re-check editor and V4, because they may have changed during preparation.
printf '%s  %s\n' "$V4_SHA" "$V4" | sha256sum -c -
ACTUAL_EDITOR_SHA="$(sha256sum "$EDITOR" | cut -d' ' -f1)"
if [[ "$ACTUAL_EDITOR_SHA" == "$OLD_EDITOR_SHA" ]]; then
  printf '%s\n' "STEP 2/2: installing ONLY the reviewed standalone editor JS."
  NEXT="$(mktemp /config/www/viomi/.viomi-visual-editor.next.XXXXXXXX)"
  cp -- "$WORK/viomi_visual_editor.js" "$NEXT"
  chmod 0644 "$NEXT"
  printf '%s  %s\n' "$NEW_EDITOR_SHA" "$NEXT" | sha256sum -c -
  [[ ! -L "$EDITOR" && "$(sha256sum "$EDITOR" | cut -d' ' -f1)" == "$OLD_EDITOR_SHA" ]]
  mv -f -- "$NEXT" "$EDITOR"
  NEXT=""
else
  [[ "$ACTUAL_EDITOR_SHA" == "$NEW_EDITOR_SHA" ]]
  printf '%s\n' "STEP 2/2: editor is already at the expected version."
fi
printf '%s  %s\n' "$NEW_EDITOR_SHA" "$EDITOR" | sha256sum -c -
printf '%s  %s\n' "$V4_SHA" "$V4" | sha256sum -c -
printf '%s\n' "PASS: private K11 mask and standalone JS verified."
printf '%s\n' "Lovelace resource version to use:"
printf '%s\n' "/local/viomi/viomi-visual-editor.js?v=visual-editor-1006cd1328297385"
printf '%s\n' "No robot command, archive replacement, V4 write or floor-control mutation."
