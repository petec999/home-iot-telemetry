#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One-shot private PNG publication of already validated Viomi parter K11 mask.

Requires explicit approval for THIS write. Only creates one immutable file:
  /media/viomi-native-preview/saved-parter-native-mask-6eadf6f077fa1939.png

- Rebuilds the verified native archive and compares the *entire* named PNG
  byte-for-byte; rejects any change since successful read-only diagnostic.
- Hard-pins expected full source PNG SHA256, grid SHA256 and mask SHA256.
- No robot connection/commands, no saved-map/archive writes, no UI changes.
- If the output exists, requires exact bytes; never replaces another file.
- Prints no private map pixels, names, credentials or house coordinates.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile

EXPORT_SHA = "040c9dcdd79916c82ea746cdd068c0b048dd75c4bf7ea9cec7594ede42039403"
FLOOR = "parter"
FILE = "saved-parter-native-mask-6eadf6f077fa1939.png"
SOURCE_SHA = "6eadf6f077fa1939a3b8dbb0a0622031400c51991a70d079c4247771faeafcae"
GRID_SHA = "ee135c048410ce6df312479ee135654709402e606f8facccf8446b463c615caa"
MASK_SHA = "af02238508275650885c86701601899d7f1e03f50c46e5e756bc26e855fa640c"
DIMENSIONS = (365, 493)
LABEL_COUNT = 5


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    # The bridge stages approved Python companions next to the entry point;
    # GitHub keeps this entry in visual-editor/ and the exporter one level up.
    # Both locations still require exactly the same pinned SHA-256.
    nearby = Path(__file__).resolve().with_name("export_native_masks.py")
    source = nearby if nearby.is_file() else nearby.parent.parent/"export_native_masks.py"
    require(source.is_file() and not source.is_symlink() and
            source.stat().st_nlink == 1 and
            sha(source.read_bytes()) == EXPORT_SHA,
            "Export module differs from pinned verified code")

    spec = importlib.util.spec_from_file_location("_pinned_viomi_k11_export", source)
    require(spec is not None and spec.loader is not None,
            "Cannot load pinned Viomi mask exporter")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    target = module.MEDIA / FILE
    require(module.MEDIA == Path("/media/viomi-native-preview") and
            target.parent == module.MEDIA and target.name == FILE and
            not target.is_symlink(),
            "Mask destination differs from reviewed private Media path")

    with tempfile.TemporaryDirectory(prefix="viomi-k11-private-publish-") as tmp:
        # Toolkit is the same pinned public native decoder used by the
        # previously approved no-write diagnostic.
        toolkit = module.native.toolkit_path(Path(tmp), None)
        meta, png = module.snapshot(FLOOR, toolkit)

    expected = {
        "floor": FLOOR,
        "filename": FILE,
        "source_image_sha256": SOURCE_SHA,
        "native_grid_sha256": GRID_SHA,
        "mask_sha256": MASK_SHA,
        "image_width": DIMENSIONS[0],
        "image_height": DIMENSIONS[1],
        "labels": LABEL_COUNT,
        "room_navigation_authorized": False,
        "robot_commands": 0,
        "archive_writes": 0,
    }
    require(meta == expected and sha(png) == MASK_SHA,
            "Saved archive, names, image or mask changed since no-write qualification")
    require(png.startswith(b"\x89PNG\r\n\x1a\n") and len(png)<8*1024*1024,
            "Unexpected native mask PNG bytes")
    existed = target.exists()
    # The reviewed exporter writes via an exclusive temp and hard link. It
    # accepts an existing destination only when its bytes are identical.
    module.native.write_private_media(target, png)
    require(target.is_file() and not target.is_symlink() and
            sha(target.read_bytes()) == MASK_SHA,
            "Private output failed independent disk readback verification")

    print(json.dumps({
        "state": "verified_existing" if existed else "created_private_mask",
        "path": str(target),
        "bytes": len(png),
        "sha256": MASK_SHA,
        "source_verified": True,
        "floor": FLOOR,
        "diagnostic_mask_only": True,
        "archive_writes": 0,
        "robot_commands": 0,
        "no_original_files_overwritten": True,
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Fail closed without echoing private filesystem content to logs.
        print(json.dumps({"state": "refused", "error_type": type(exc).__name__}))
        raise SystemExit(2)
