# Viomi V8 Local Map Manager — Offline Toolkit

**Release candidate: 0.1.0-rc.1 (offline toolkit only).**

Inspect archived Viomi V8 visualization maps, generate standalone PNG/SVG previews and audit virtual wall records without connecting to a vacuum, Home Assistant or Xiaomi Cloud. This is the first portable module of a larger project investigating stock-firmware map management.

## Features

- Bounded zlib decoding with section-level diagnostics and SHA-256 source fingerprints.
- PNG and self-contained SVG floor previews, room labels, virtual walls and cleaning areas where coordinates can be interpreted.
- Restriction-record inspection: absent section is not the same as an explicitly empty list; duplicates and unknown metadata are retained.
- Strict mode rejects partial layouts, unknown flags and inferred section boundaries.
- No third-party Python runtime dependencies. No embedded household addresses, credentials or private maps. No device commands.

## Quick start

Requirements: Python 3.10 or later on Linux (CI verified on 3.10 and 3.13), and a local exported **zlib-compressed visualization map**. The output directory must support hard links for atomic publication. Other platforms are not yet qualified. Obtain only this directory from the pinned candidate checkpoint; do not run the household-specific installers from the repository root.

```sh
python3 audit-map-sections.py --self-test
python3 audit-wall-readback.py --self-test
python3 -m unittest discover -s tests -v
python3 audit-map-sections.py floor.bin
python3 audit-map-sections.py --strict floor.bin
python3 audit-map-sections.py --preview-dir ./previews floor.bin
python3 audit-wall-readback.py floor.bin
```

Normal inspection may return partial results with explicit warnings. Strict mode is conservative, not a proof of format correctness. Overlays use the reference 800 × 800 grid (0.05 m/cell); other grid sizes omit overlays. PNG/SVG are visualization files, not a navigation backup. The tools do not overwrite existing conflicting preview files. Identical previews can be reused. Input streams are capped at 32 MiB (compressed and decompressed), list records at 10,000, map names at 256 and history points at 1,000,000. These are toolkit resource limits, not claims about firmware capabilities.

## Compatibility and evidence

Research hardware: Viomi V8, firmware 3.5.3_0017. Compatibility with other variants and all firmware revisions has not been established. The test corpus is synthetic; it checks malformed inputs, orientations, masks, SVG escaping, output conflicts, inferred boundaries and restriction records. Public test fixtures do not contain real floor plans.

Verified CI: [run 47632080088](https://github.com/petec999/home-iot-telemetry/actions/runs/47632080088), source commit `87105afa3d27cd201eca1d27fb8f76a9ec106293`: both Python versions passed compilation, two parser self-tests and 15 unittest cases. No hardware commands were issued by CI.

## What this release candidate does NOT do

- Export maps from the cloud or device, install a Home Assistant integration, or control the vacuum.
- Restore native SLAM data, switch between floors, edit firmware or enforce virtual walls.
- Verify that an archived visualization map matches the current physical or navigation map.

The broader project's same-map native replay on stock firmware has separate hardware evidence; it does not establish two-floor restoration. The public integration and interactive HA card need their own installation, regression and hardware gates before release.

## Development and privacy

This directory is the portable deliverable. The parent repository contains legacy and household-specific research history; **do not redistribute the whole branch as a sanitized package**. Report errors with synthetic/redacted fixtures, Python version, firmware version and minimal steps. Never attach credentials, tokens, SSH keys, actual home geometry or private screenshots. See [release policy](RELEASE.md), [credits and licensing review](NOTICE.md) and [changelog](CHANGELOG.md).

## Internal packaging

The [candidate manifest](candidate-manifest.json) pins every included source file to its Git blob hash. To check or build a local review archive (not publish a release):

```sh
python3 build_candidate.py --self-test
python3 build_candidate.py --output /tmp/viomi-offline-0.1.0-rc.1.zip
```

The archive is deterministic and contains only explicitly allowlisted files. Existing output files are not overwritten. Do not redistribute before completing the licensing review.
