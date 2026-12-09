# Safe offline audit of an already saved 3iRobotix upload

This is a **read-only, local-only** inspection procedure. It does not
capture a new upload, discover the robot or its network address, contact
cloud services, change Home Assistant, or invoke `arrange_room`.

## Prerequisites

1. A previously captured and retained **raw zlib-compressed 3iRobotix
   uploaded-map stream** from an authorized source. It must not be a
   screenshot, an HA PNG/JPEG, an MRPT scheme, a stock `RobotApp` ELF,
   or a guessed map archive.
2. An independently recorded **SHA-256** of the exact compressed file,
   ideally recorded at capture time. A checksum calculated later can
   verify that the file stayed unchanged since that later moment, but
   does not establish capture authenticity or native-map identity.
3. Python 3.12+ on a local Linux system, with the files in the
   `native-editor` directory available as a group. No dependencies
   are downloaded by the audit.

## Usage (do not copy private files into a public repository)

```bash
python3 audit_saved_3i_upload.py \
  --input /absolute/private/path/already-saved-3i-map.zlib \
  --sha256 YOUR_RECORDED_64_CHARACTER_LOWERCASE_HEX_DIGEST
```

The program requires an absolute path, refuses the final path if it
is a symlink, opens the file with `O_RDONLY | O_NOFOLLOW | O_NONBLOCK`,
checks that it is regular and at most 16 MiB, and verifies the exact
SHA. It inflates at most 32 MiB and refuses trailing/incomplete zlib
streams. Failure exits with code 2 and a *sanitized* JSON
refusal, never the path, map ID, digest, geometry or exception text.
The only additional field is `refusal_phase`, one of six fixed labels:
`local_file`, `compressed_stream`, `threei_block_index`,
`segment_evidence`, `segment_raster`, or `segment_topology`.
These distinguish input/integrity errors from unsupported compression,
block structure, segment records, raster constraints, and connected
component limits without exposing private parser messages. A refusal is not evidence that the
robot lacks room-edit capability.

On success the output is **only a short JSON summary**, including
bounded structural block counts. A segment table, if present, can
also be cross-checked against the saved image raster/topology, without
printing names or private coordinates. The summary distinguishes the
number of raster labels, labels with or without a matching name record,
and name records without raster pixels. A mismatch is an observation,
not proof of a broken map or a mapping to a native room. Unknown sections
are not treated as proven native room semantics.

The parser deliberately has no `--write`, `--apply`, `--send`,
`--upload` or device-address option. It never writes an output file.
Direct CLI execution also disables Python bytecode cache creation before
loading dependencies; the subprocess regression checks that successful
and refused inputs leave a fresh local source directory unchanged.

## Interpretation and limitations

A PASS confirms that a **given file** matches the supplied SHA and the
implemented conservative public 3iRobotix/Valetudo structural profile.
It does **not** prove that this file came from the user's Viomi V8, is
the currently active floor, corresponds to a native MRPT scheme, uses
the stock firmware `pointArr` frame, or can be used to divide a room.
It does not establish timestamp, provenance, or physical map identity.

If the saved file is not available, do **not** fabricate a replacement
from the HA image entity or issue a mutating map request to obtain one.
Obtaining a *new* authentic capture remains a separate owner-controlled,
authorized read-only workflow. Respect existing HA bridge restrictions.

The output has `firmware_map_write_authorized: false`; an offline audit
must never be treated as permission to edit maps, move the robot, or
restore a physical floor. The current native floor-identity safeguards
remain in force.

CI validates the parser with synthetic zlib uploads, private room
names, malformed sources, symlinks, invalid SHA values, and
byte-for-byte privacy tests. No real household map is committed.

## 09.12.2026 — historical V8 data and a second exact room-table layout

An authorized read-only run on the two checksum-verified private historical
Viomi V8 cloud exports (28 November and 5 December) reached the
`segment_evidence` refusal stage on both. This means the compressed stream
and candidate block inventory passed; it does not identify a corrupt map
or the exact reason for the room-table refusal.

The independent [PiotrMachowski parser](https://github.com/PiotrMachowski/Python-package-vacuum-map-parser-viomi/blob/master/src/vacuum_map_parser_viomi/map_data_parser.py)
implements a chain of length-prefixed map names, each followed by U32
`map_arg`, stopping when the argument is <= 1, then room records and
six opaque trailing bytes. The earlier strict single-name profile did
not recognize that layout. The offline parser now tries both explicit
profiles and requires exactly one full-consumption match. The chain is
bounded to 32 names, 255 room records and exactly six trailer bytes.
Duplicate room IDs, arbitrary leftover bytes and ambiguous profiles
are refused. The contents and meaning of the six bytes are not asserted.
Output only adds the fixed profile label and a count of map name records.
No names, IDs, positions, bytes or source hashes are published.

This is a candidate correction based on independently published parsing
logic and the previous local audit implementation. Synthetic tests do
not establish which layout the two real exports use: an individually
authorized repeat audit is still necessary. All map identity and stock
firmware write/coordinate safeguards remain unchanged.
