#!/usr/bin/env python3
"""CI-only synthetic Python -> JS workspace fixture. No household data."""
import json
from pathlib import Path
import sys
import native_3i_dual_split_preview as p
import native_3i_geometry_match as g
from test_native_3i_dual_split_preview import source
blobs,decoder,sha=source()
png=p.private_native_workspace(*blobs[1:],decoder,
      expected_source_sha256=sha[1:],archive_label="parter",archive_sha256="b"*64)
value=p.native_preview(*blobs[1:],decoder,
      expected_source_sha256=sha[1:],native_room_id=18,start=(9,0),end=(9,9))
Path(sys.argv[1]).write_bytes(png)
Path(sys.argv[2]).write_text(json.dumps({"preview_sha256":g.sha(value.preview_cells),
                                     "stability":value.minimum_child_stability}))
