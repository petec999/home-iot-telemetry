#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# OWNER-OPERATED / MANUAL. Persistent authenticated HA room split + UI.
# Takes the exported private K11 plan from a *local HA* temporary file.
# Private JSON/map pixels are NEVER committed to public GitHub.
#
# User confirmation: bash owner_persist_k11.sh --apply SHA256_OF_PRIVATE_JSON
#
# Only two NEW private files and one standalone editor JS are written.
# No robot commands, Floor Control, native archive or V4-card changes.
set -euo pipefail
umask 077

if [[ "$#" -ne 2 || "$1" != "--apply" ||
      ! "$2" =~ ^[a-f0-9]{64}$ ]]; then
  printf '%s\n' "No changes. Usage: bash owner_persist_k11.sh --apply PRIVATE_JSON_SHA256" >&2
  exit 2
fi
readonly INPUT_SHA="$2"
readonly PLAN="/tmp/viomi-private-parter.json"
readonly REF="918b01e1d36469202782b0b899b50891dffddee6"
readonly BASE="https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/visual-editor"
readonly EDITOR="/config/www/viomi/viomi-visual-editor.js"
readonly OLD_EDITOR_SHA="1006cd13282973853ad8df6944c1b0466504d62a27eddf3c91f8891b5727a82e"
readonly NEW_EDITOR_SHA="721a4ebeae6d5358005e421e34b9046e0245980e598bf3266d42019b1f756576"
readonly V4="/config/www/viomi/viomi-room-map.js"
readonly V4_SHA="d55bcc0a5544ceed57aac2a3b722a165329aa27eb177fcfb518a3c031b76a198"
readonly TARGET_JSON="/config/viomi-map-manager/private-room-splits-v1/parter.json"
readonly TARGET_MEDIA="/media/viomi-native-preview/saved-parter-native-plan-6eadf6f077fa1939.png"

for program in bash curl sha256sum python3 mktemp stat; do
  command -v "$program" >/dev/null || { echo "Missing $program" >&2; exit 3; }
done
[[ -f "$PLAN" && ! -L "$PLAN" && "$(stat -c %h "$PLAN")" == 1 ]]
[[ "$(stat -c %s "$PLAN")" -gt 0 && "$(stat -c %s "$PLAN")" -le 4096 ]]
printf '%s  %s\n' "$INPUT_SHA" "$PLAN" | sha256sum -c -
[[ -f "$EDITOR" && ! -L "$EDITOR" && -f "$V4" && ! -L "$V4" ]]
[[ -d "/config/www/viomi" && ! -L "/config/www/viomi" ]]
[[ "$(stat -c %h "$EDITOR")" == 1 && "$(stat -c %h "$V4")" == 1 ]]
printf '%s  %s\n' "$V4_SHA" "$V4" | sha256sum -c -

current="$(sha256sum "$EDITOR" | cut -d' ' -f1)"
if [[ "$current" != "$OLD_EDITOR_SHA" && "$current" != "$NEW_EDITOR_SHA" ]]; then
  echo "STOP: Installed visual editor has an unreviewed version" >&2
  exit 4
fi
WORK="$(mktemp -d /tmp/viomi-k11-shared.XXXXXXXX)"
NEXT=""
cleanup(){
  if [[ -n "$NEXT" && -f "$NEXT" && ! -L "$NEXT" ]]; then rm -f -- "$NEXT"; fi
  if [[ "$WORK" == /tmp/viomi-k11-shared.* && -d "$WORK" ]]; then rm -rf -- "$WORK"; fi
}
trap cleanup EXIT

fetch(){
  local path="$1" expected="$2" target="$3"
  curl --fail --silent --show-error --location --retry 2 --max-time 50 \
       "$BASE/$path" --output "$target"
  printf '%s  %s\n' "$expected" "$target" | sha256sum -c -
}
fetch "private_native_split_store.py" \
      "f884aaa82d9cbc361e2d5bdc2fef6093d0e55149906adede7ee42805f8c9dc86" \
      "$WORK/private_native_split_store.py"
fetch "viomi_visual_editor.js" \
      "$NEW_EDITOR_SHA" "$WORK/viomi_visual_editor.js"

echo "STEP 1/2: independently replay cut against authenticated native K11 mask"
python3 "$WORK/private_native_split_store.py" --plan "$PLAN"
printf '%s  %s\n' "$V4_SHA" "$V4" | sha256sum -c -
echo "STEP 2/2: create private HA plan and install standalone editor"
python3 "$WORK/private_native_split_store.py" --plan "$PLAN" --apply
[[ -f "$TARGET_JSON" && ! -L "$TARGET_JSON" ]]
[[ -f "$TARGET_MEDIA" && ! -L "$TARGET_MEDIA" ]]
printf '%s  %s\n' "$V4_SHA" "$V4" | sha256sum -c -
current="$(sha256sum "$EDITOR" | cut -d' ' -f1)"
if [[ "$current" == "$OLD_EDITOR_SHA" ]]; then
  NEXT="$(mktemp /config/www/viomi/.viomi-visual-editor.next.XXXXXXXX)"
  cp -- "$WORK/viomi_visual_editor.js" "$NEXT"
  chmod 0644 "$NEXT"
  printf '%s  %s\n' "$NEW_EDITOR_SHA" "$NEXT" | sha256sum -c -
  [[ ! -L "$EDITOR" && "$(sha256sum "$EDITOR" | cut -d' ' -f1)" == "$OLD_EDITOR_SHA" ]]
  mv -f -- "$NEXT" "$EDITOR"
  NEXT=""
else
  [[ "$current" == "$NEW_EDITOR_SHA" ]]
fi
printf '%s  %s\n' "$NEW_EDITOR_SHA" "$EDITOR" | sha256sum -c -
printf '%s  %s\n' "$V4_SHA" "$V4" | sha256sum -c -
echo "PASS: persisted K11/Kuchnia to private HA config and authenticated Media."
echo "PASS: updated standalone JS, untouched original V4, archives and robot."
echo "Lovelace resource version:"
echo "/local/viomi/viomi-visual-editor.js?v=visual-editor-721a4ebeae6d5358"
echo "NOTE: new edits still save locally; HA project import requires a separate authorized operation."
