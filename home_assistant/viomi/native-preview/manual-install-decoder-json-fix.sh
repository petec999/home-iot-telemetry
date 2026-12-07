#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Explicit owner-run HA Advanced SSH installer. This file must itself be
# fetched by immutable commit and SHA-256 verified before execution.
# No robot commands, no map-archive edits, no HA Core restart.
set -eu
umask 077

if [ -z "$(printenv SUPERVISOR_TOKEN 2>/dev/null || true)" ]; then
  echo 'ERROR: Run in the HA Advanced SSH & Web Terminal add-on with Supervisor API access.' >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1 ||
   ! command -v sha256sum >/dev/null 2>&1; then
  echo 'ERROR: python3, curl, and sha256sum required.' >&2
  exit 1
fi

workdir="$(mktemp -d /tmp/viomi-jsonfix-XXXXXXXX)"
trap 'rm -rf "$workdir"' EXIT HUP INT TERM
ref_fix='00ae8c8dbafe3bd96a828134bc8db8c9c8c506c6'
ref_compare='a587942031cebb92b85c87c65c3546d1d21e7676'
repo='https://raw.githubusercontent.com/petec999/home-iot-telemetry'
sub='home_assistant/viomi/native-preview'
for filename in build_decoder_json_fix.py install_decoder_json_fix.py install.py; do
  curl -fsSL --retry 2 --connect-timeout 12 "$repo/$ref_fix/$sub/$filename" \
    -o "$workdir/$filename"
done
curl -fsSL --retry 2 --connect-timeout 12 \
  "$repo/$ref_compare/$sub/compare_current_saved_floor.py" \
  -o "$workdir/compare_current_saved_floor.py"

(
  cd "$workdir"
  printf '%s\n' \
    '8cdc426b67012960dbd3063ec10abcbb338cec4eb003a4899864e565f0486b75  build_decoder_json_fix.py' \
    '843b21a2b9fab189953eda630daf2d0dd2e7e4d8d268567e6bf7d4c4a79bdd29  install_decoder_json_fix.py' \
    'b243fca41349f18cc2747c19ecfd2f6d1acf6fc0df720bad07d8436f10ca9502  install.py' \
    '6ea5a4ecaee1171e64bb1db704017fd2aed64d39427fdf48456023dbdf83e479  compare_current_saved_floor.py' \
    | sha256sum -c -

  echo '=== Etap 1: porownanie biezacej mapy z zapisanym parterem/pietrem (tylko odczyt) ==='
  python3 compare_current_saved_floor.py

  echo '=== Etap 2: weryfikacja poprawki dekodera bez zapisu ==='
  python3 build_decoder_json_fix.py

  echo '=== Etap 3: atomowa instalacja i reload jedynie Floor Control ==='
  python3 install_decoder_json_fix.py

  echo '=== Etap 4: ponowne porownanie mapy (tylko odczyt) ==='
  python3 compare_current_saved_floor.py

  echo '=== Zakonczono: sprawdz w HA, czy status parteru jest rozpoznany i wymaga potwierdzenia ==='
)
