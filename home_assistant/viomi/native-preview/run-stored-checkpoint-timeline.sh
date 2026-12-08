#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Owner-operated read-only Viomi checkpoint chronology from stored HA evidence.
# No SSH to robot, HA API calls, shell commands to devices, map or HA writes.
set -euo pipefail
umask 077

REPO="petec999/home-iot-telemetry"
REF="8d401911170861a1bba99a20e0e231c74769cbdf"
BASE="https://raw.githubusercontent.com/${REPO}/${REF}/home_assistant/viomi/native-preview"
DIR="$(mktemp -d /tmp/viomi-stored-checkpoints.XXXXXXXX)"
trap 'rm -rf -- "$DIR"' EXIT

for FILE in \
  audit_stored_checkpoint_timeline.py \
  diagnose_unfinished.py \
  audit_scheme_grid_consistency.py \
  compare_current_saved_floor.py
do
  curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 12 \
       --max-time 60 "$BASE/$FILE" -o "$DIR/$FILE"
done

(
  cd "$DIR"
  printf '%s  %s\n' \
    "55f2e46d21551fe9243980ecb4e209f23b308519019c7a94ab061adb44e1333a" "audit_stored_checkpoint_timeline.py" \
    "13e2b4ba1a442a5ea90461d8da57b49aade34133ab27d72a54b6b2f6ab989505" "diagnose_unfinished.py" \
    "b12cdb2521de9c5f8493680a942e8f889f3cf0867af00627ec7da052d46f2610" "audit_scheme_grid_consistency.py" \
    "0e52c20607e000ce897070cebbd318ea3dec9877d8ba2fcbd96a924993ce0536" "compare_current_saved_floor.py" | sha256sum -c -
)

# Isolated Python: add ONLY the just-verified private temporary module path.
# -B prevents __pycache__ writes; sources and evidence are never modified.
python3 -I -B -c \
  'import sys,runpy; sys.path.insert(0,sys.argv[1]); sys.argv=sys.argv[2:]; runpy.run_path(sys.argv[0],run_name="__main__")' \
  "$DIR" "$DIR/audit_stored_checkpoint_timeline.py" "$@"
