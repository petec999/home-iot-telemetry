#!/usr/bin/env python3
"""Install a narrowly scoped Viomi live-map fallback into Robot Vacuum Map.

Only affects rendering, never robot commands. On the observed zero-ID
navigate/realtime section mismatch, retry the independently parsed prefix.
Partial maps expose no rooms (no room/zone controls in our Viomi card).
Requires HA Core restart; backup stored outside the integration.
"""
import argparse
import ast
import json
import os
from pathlib import Path
import tempfile
import time

IMPORT = "from vacuum_map_parser_viomi.map_data_parser import ViomiMapDataParser"
MARKER = "# VIOMI_PARTIAL_MAP_FALLBACK_V1"
PATCH = r'''
# VIOMI_PARTIAL_MAP_FALLBACK_V1
import logging as _viomi_logging
import re as _viomi_re
import struct as _viomi_struct

from vacuum_map_parser_viomi.map_data_parser import ViomiMapDataParser as _OriginalViomiParser

_viomi_log = _viomi_logging.getLogger(__name__)
_viomi_error = _viomi_re.compile(
    r"error parsing section (navigate|realtime) at offset (0x[0-9a-f]+): "
    r"magic check failed\. Magic: (0x[0-9a-f]+), Map ID: 0x0",
    _viomi_re.IGNORECASE,
)

def _viomi_valid_prefix(raw, error):
    match = _viomi_error.fullmatch(str(error))
    if not match or len(raw) < 8:
        return None
    flags, mid = _viomi_struct.unpack_from("<II", raw)
    bit = 64 if match[1].lower() == "navigate" else 128
    end = int(match[2], 16)
    if mid != 0 or not flags & bit or not flags & 2:
        return None
    if flags & ~0x78ff or not 8 <= end <= len(raw)-4:
        return None
    magic = _viomi_struct.unpack_from("<I", raw, end)[0]
    if not magic or magic != int(match[3], 16):
        return None
    image_start = 4 + (44 if flags & 1 else 0)
    if image_start+40 > end:
        return None
    image_id = _viomi_struct.unpack_from("<I", raw, image_start)[0]
    h, w = _viomi_struct.unpack_from("<II", raw, image_start+12)
    if image_id != mid or not (0<h<=16384 and 0<w<=16384):
        return None
    if image_start+40+h*w > end:
        return None
    return _viomi_struct.pack("<I", flags & (bit-1)) + raw[4:end]

class ViomiMapDataParser(_OriginalViomiParser):
    _viomi_partial = False

    def parse(self, raw, *args, **kwargs):
        try:
            result = super().parse(raw, *args, **kwargs)
        except ValueError as exc:
            prefix = _viomi_valid_prefix(raw, exc)
            if prefix is None:
                raise
            # Re-run the upstream parser; never accept an invalid image/prefix.
            result = super().parse(prefix, *args, **kwargs)
            if result.image is None or result.image.is_empty:
                raise exc
            # No room metadata or calibration-dependent commands from our card.
            result.rooms = {}
            if not self._viomi_partial:
                _viomi_log.warning("Viomi: partial map preview; room controls unavailable: %s", exc)
            self._viomi_partial = True
            return result
        if self._viomi_partial:
            _viomi_log.info("Viomi: complete map decoding restored")
        self._viomi_partial = False
        return result
'''

def self_test():
    import struct
    import sys
    import types
    name="vacuum_map_parser_viomi.map_data_parser"
    old=sys.modules.get(name)
    stub=types.ModuleType(name)
    class Original:
        def parse(self, raw, *args, **kwargs):
            flags=struct.unpack_from("<I",raw)[0]
            if flags & 128:
                raise ValueError("error parsing section realtime at offset 0x30: magic check failed. Magic: 0x2, Map ID: 0x0")
            assert flags==2 and len(raw)==48
            return types.SimpleNamespace(image=types.SimpleNamespace(is_empty=False),rooms={10:"room"})
    stub.ViomiMapDataParser=Original
    sys.modules[name]=stub
    try:
        scope={"__name__":"test_viomi"}
        exec(compile(PATCH,"<patch>","exec"),scope)
        raw=struct.pack("<II",130,0)+bytes(8)+struct.pack("<II",2,2)+bytes(20)+bytes(4)+struct.pack("<I",2)
        assert len(raw)==52
        cls=scope["ViomiMapDataParser"]
        p=cls()
        assert p.parse(raw).rooms=={} and p._viomi_partial
        assert p.parse(struct.pack("<I",2)+raw[4:48]).rooms=={10:"room"} and not p._viomi_partial
        for bad in [raw[:47],raw[:4]+struct.pack("<I",4)+raw[8:],raw[:48]+struct.pack("<I",3)]:
            try:
                p.parse(bad)
            except ValueError:
                pass
            else:
                raise AssertionError("Invalid map accepted")
    finally:
        if old is None:
            sys.modules.pop(name,None)
        else:
            sys.modules[name]=old
    print("PASS: partial preview, invalid input rejection, full-map recovery")

def install():
    root=Path("/config/custom_components/robot_vacuum_map")
    target=root/"connector/vacuums/vacuum_viomi.py"
    manifest=json.loads((root/"manifest.json").read_text())
    if not any(x.startswith("vacuum-map-parser-viomi==0.1.3") for x in manifest.get("requirements",[])):
        raise SystemExit("Unsupported parser dependency: no changes")
    old=target.read_text()
    if MARKER in old:
        print("Already patched; restart Core if not done")
        return
    if old.count(IMPORT)!=1:
        raise SystemExit("Unexpected Viomi source: no changes")
    new=old.replace(IMPORT,PATCH.strip(),1)
    ast.parse(new)
    compile(new,str(target),"exec")
    folder=Path("/config/viomi-parser-backups")
    folder.mkdir(exist_ok=True,mode=0o700)
    backup=folder/("vacuum_viomi-"+str(time.time_ns())+".py")
    backup.write_text(old)
    os.chmod(backup,0o600)
    fd,tmp=tempfile.mkstemp(prefix=".viomi-",suffix=".tmp",dir=target.parent)
    try:
        with os.fdopen(fd,"w") as f:
            f.write(new)
        os.chmod(tmp,target.stat().st_mode & 0o777)
        os.replace(tmp,target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print("PATCH OK; backup:",backup)
    print("Restart HA Core to activate. No robot commands were sent.")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    self_test()
    if not args.self_test:
        install()
