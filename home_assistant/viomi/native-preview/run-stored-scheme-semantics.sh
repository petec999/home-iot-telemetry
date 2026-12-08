#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Explicit owner-run, private ZIP *read-only* full CSchemeData audit.
# 2 immutable GitHub commits; 8 exact SHA-256 pins; no robot/HA API calls.
set -euo pipefail
umask 077

REPO="petec999/home-iot-telemetry"
REF="757cec2d70ba01c44c8dcc00f4ea30d4619f27ad"
DECODER_REPO="petec999/viomi-v8-local-map-manager"
DECODER_REF="fad7bd5b955c67a0ed71da4d328d645c40ba8704"
BASE="https://raw.githubusercontent.com/${REPO}/${REF}/home_assistant/viomi/native-preview"
DIR="$(mktemp -d /tmp/viomi-stored-scheme.XXXXXXXX)"
trap 'rm -rf -- "$DIR"' EXIT

for FILE in \
  audit_stored_scheme_semantics.py \
  audit_scheme_semantic_sections.py \
  audit_stored_checkpoint_timeline_v2.py \
  audit_stored_checkpoint_timeline.py \
  audit_scheme_grid_consistency.py \
  compare_current_saved_floor.py \
  diagnose_unfinished.py
do
  curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 12 \
       --max-time 60 "$BASE/$FILE" -o "$DIR/$FILE"
done
curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 12 \
     --max-time 60 \
     "https://raw.githubusercontent.com/${DECODER_REPO}/${DECODER_REF}/tools/native_mrpt.py" \
     -o "$DIR/native_mrpt.py"

(
  cd "$DIR"
  printf '%s  %s\n' \
    "0123bbe1329f5a997cd4d16759a04a8978d900156c1b18886c2b662402bfd696" "audit_stored_scheme_semantics.py" \
    "be35d7460346eba0f9a2bedfe47c8b10170b58ae2dd996aeead569d2c7894da0" "audit_scheme_semantic_sections.py" \
    "d10a39f7a7bdff9078c056777be0c1cafc09b113f82f98216da12cdd48429f62" "audit_stored_checkpoint_timeline_v2.py" \
    "55f2e46d21551fe9243980ecb4e209f23b308519019c7a94ab061adb44e1333a" "audit_stored_checkpoint_timeline.py" \
    "b12cdb2521de9c5f8493680a942e8f889f3cf0867af00627ec7da052d46f2610" "audit_scheme_grid_consistency.py" \
    "0e52c20607e000ce897070cebbd318ea3dec9877d8ba2fcbd96a924993ce0536" "compare_current_saved_floor.py" \
    "13e2b4ba1a442a5ea90461d8da57b49aade34133ab27d72a54b6b2f6ab989505" "diagnose_unfinished.py" \
    "ffc26d41902164a9f82d713d990aa61273b67dc8bef82cad11bfb80bc02464b4" "native_mrpt.py" \
    | sha256sum -c -
)

# No stored credentials required. -I isolates Python, -B disables .pyc writes.
# Module path is added only after ALL scripts and the decoder pass SHA checks.
python3 -I -B -c \
  'import sys,runpy; sys.path.insert(0,sys.argv[1]); sys.argv=sys.argv[2:]; runpy.run_path(sys.argv[0],run_name="__main__")' \
  "$DIR" "$DIR/audit_stored_scheme_semantics.py" "$@"
