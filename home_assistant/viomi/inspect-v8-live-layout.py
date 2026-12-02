#!/usr/bin/env python3
"""Read-only Viomi V8 layout comparison for sections 0-7.

Field order derived from the 2021 Mi Home V8 map schema; implementation is
independent. IDs are reported per section, never used to locate boundaries.
A successful prefix parse does not validate later sections or a SLAM backup.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import zlib

LIMIT = 32 * 1024 * 1024
NAMES = ("status", "image", "history", "charger", "restricted",
         "cleaning_areas", "navigate", "realtime")


def inspect(raw):
    dec = zlib.decompressobj()
    data = dec.decompress(raw, LIMIT + 1)
    if len(data) > LIMIT or not dec.eof or dec.unused_data or len(data) < 8:
        raise ValueError("Invalid or oversized zlib stream")
    flags, = struct.unpack_from("<I", data)
    pos = 4
    report = {"flags": hex(flags), "sha256": hashlib.sha256(raw).hexdigest(),
              "bytes": len(data), "sections": {}, "restore_supported": False}

    def take(n):
        nonlocal pos
        if n < 0 or n > len(data) - pos:
            raise ValueError(f"Truncated field at {pos}, size {n}")
        b = data[pos:pos+n]
        pos += n
        return b

    def unpack(fmt):
        return struct.unpack("<" + fmt, take(struct.calcsize("<" + fmt)))

    def count_records(n, size):
        if n > 300000:
            raise ValueError(f"Unreasonable record count {n}")
        take(n * size)

    for bit, name in enumerate(NAMES):
        if not flags & (1 << bit):
            continue
        start = pos
        try:
            mid, = unpack("I")
            info = {"offset": start, "id": mid}
            if name == "status":
                values = unpack("10I")
                info.update(history_map=values[0], mode=values[1],
                            battery=values[2])
            elif name == "image":
                plan, kind, sx, sy, xmin, ymin, xmax, ymax, res = unpack("4I5f")
                if not (0 < sx <= 16384 and 0 < sy <= 16384 and sx * sy <= LIMIT):
                    raise ValueError(f"Invalid grid {sx} x {sy}")
                cells = take(sx * sy)
                from collections import Counter
                hist = Counter(cells)
                info.update(plan=plan, map_type=kind, size_x=sx, size_y=sy,
                            grid_bytes=len(cells), resolution=res if math.isfinite(res) else None,
                            bounds=[v if math.isfinite(v) else None for v in (xmin,ymin,xmax,ymax)],
                            room_ids=sorted({x if x < 60 else x-50 for x in hist if 10 <= x <= 109}))
            elif name == "history":
                plan, n = unpack("2I")
                count_records(n, 9)
                info.update(pose_id=plan, points=n)
            elif name == "charger":
                take(12)
            elif name in ("restricted", "cleaning_areas"):
                plan, n = unpack("2I")
                count_records(n, 92)
                info.update(plan=plan, count=n)
            elif name == "navigate":
                plan, x, y, angle = unpack("I3f")
                info.update(plan=plan, coordinates_finite=all(map(math.isfinite,(x,y,angle))))
            elif name == "realtime":
                pose, update = unpack("IB")
                take(12)
                info.update(pose_id=pose, update=update)
            info["bytes"] = pos-start
            report["sections"][name] = info
        except ValueError as exc:
            report["error"] = {"section": name, "offset": pos, "message": str(exc)}
            break

    ids = {name: info["id"] for name, info in report["sections"].items()}
    report["section_ids"] = ids
    report["ids_differ"] = len(set(ids.values())) > 1
    report["image_id"] = ids.get("image")
    report["remaining_bytes"] = len(data)-pos
    report["tail_prefix_hex"] = data[pos:pos+24].hex()
    report["prefix_parsed"] = "error" not in report and "image" in ids
    report["later_sections_not_parsed"] = hex(flags & ~255)
    return report


def self_test():
    p = lambda *a: struct.pack("<"+"I"*len(a),*a)
    # Status/image ID zero, navigation ID 2, all offsets structurally valid.
    d = p(255)+p(0)+bytes(40)
    d += p(0,0,0,2,2)+struct.pack("<5f",-1,-1,1,1,.05)+bytes([0,10,60,255])
    d += p(0,1,1)+bytes(9)
    d += p(0)+bytes(12)
    d += p(0,0,1)+bytes(92)
    d += p(0,0,0)
    d += p(2,1)+bytes(12)
    d += p(0,1)+bytes(13)
    r = inspect(zlib.compress(d))
    assert r["prefix_parsed"] and r["ids_differ"], r
    assert r["section_ids"]["navigate"] == 2 and r["remaining_bytes"] == 0
    assert r["sections"]["image"]["room_ids"] == [10]
    assert not inspect(zlib.compress(d[:-1]))["prefix_parsed"]
    print("PASS: distinct section IDs, grid, counts and truncation checks")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    if not args.files and not args.self_test:
        parser.error("Provide exported raw map file(s)")
    for path in args.files:
        with path.open("rb") as f:
            raw = f.read(LIMIT+1)
        if len(raw) > LIMIT:
            raise ValueError("Compressed map too large")
        print(json.dumps({"file": str(path), **inspect(raw)}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
