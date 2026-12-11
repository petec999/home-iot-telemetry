from typing import Self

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


# VIOMI_UNKNOWN_CHARGER_ANGLE_V2
# Target: vacuum-map-parser-viomi==0.1.3. Upstream _parse_position
# returns None for x/y == 1100 before consuming its 4-byte angle.
# Work only on a temporary parser input; keep every declared section.
import math as _viomi_math

_viomi_charger_error = _viomi_re.compile(
    r"error parsing section restricted_areas at offset (0x[0-9a-f]+): "
    r"magic check failed\. Magic: 0x0, Map ID: (0x[0-9a-f]+)",
    _viomi_re.IGNORECASE,
)

def _viomi_unknown_charger_retry(raw, error):
    """Recognize the precise zero-angle cursor bug, not arbitrary corruption."""
    match = _viomi_charger_error.fullmatch(str(error))
    if not match or type(raw) is not bytes or not 8 <= len(raw) <= 32 * 1024 * 1024:
        return None
    unpack = _viomi_struct.unpack_from
    flags, mid = unpack("<II", raw)
    # Only the published v0.1.3 feature set, with image, charger and restrictions.
    if not mid or mid != int(match[2], 16) or flags & ~0x78ff or flags & 0x1a != 0x1a:
        return None
    offset = int(match[1], 16)
    pos = 4
    if flags & 1:
        if pos + 44 > len(raw):
            return None
        pos += 44
    if pos + 40 > len(raw) or unpack("<I", raw, pos)[0] != mid:
        return None
    h, w = unpack("<II", raw, pos + 12)
    if not (0 < h <= 16384 and 0 < w <= 16384):
        return None
    pos += 40 + h * w
    if pos > len(raw):
        return None
    if flags & 4:
        if pos + 12 > len(raw) or unpack("<I", raw, pos)[0] != mid:
            return None
        count = unpack("<I", raw, pos + 8)[0]
        if count > (len(raw) - pos - 12) // 9:
            return None
        pos += 12 + count * 9
    # The independent prefix walk MUST land at this exact charger.
    # Require the sentinel and the zero angle, followed by the real map ID.
    if offset != pos + 12 or pos + 28 > len(raw):
        return None
    if unpack("<I", raw, pos)[0] != mid:
        return None
    x, y, angle = unpack("<fff", raw, pos + 4)
    if not all(_viomi_math.isfinite(v) for v in (x, y, angle)) or 1100.0 not in (x, y):
        return None
    if raw[offset:offset+4] != bytes(4):
        return None
    restrictions = pos + 16
    if unpack("<I", raw, restrictions)[0] != mid:
        return None
    # Verify the full declared restrictions block, including all 92-byte
    # records. A subsequent declared section must start at its exact end.
    count = unpack("<I", raw, restrictions + 8)[0]
    if count > (len(raw) - restrictions - 12) // 92:
        return None
    end = restrictions + 12 + 92 * count
    if flags & 0x78e0:
        if end + 4 > len(raw) or unpack("<I", raw, end)[0] != mid:
            return None
    elif end != len(raw):
        return None
    # The unmodified 0.1.3 reader expects no angle for an unknown position.
    # Do NOT modify feature flags, the map ID, restrictions or path bytes.
    return raw[:offset] + raw[offset+4:]

class ViomiMapDataParser(_OriginalViomiParser):
    _viomi_partial = False
    _viomi_charger_retry_active = False

    def parse(self, raw, *args, **kwargs):
        try:
            result = super().parse(raw, *args, **kwargs)
        except ValueError as exc:
            repaired = _viomi_unknown_charger_retry(raw, exc)
            if repaired is not None:
                # Run the complete original parser again, never a partial map.
                result = super().parse(repaired, *args, **kwargs)
                if result.image is None or result.image.is_empty or result.charger is not None:
                    raise exc
                if not self._viomi_charger_retry_active:
                    _viomi_log.warning("Viomi: repaired unknown charger angle; full sections decoded")
                self._viomi_charger_retry_active = True
                if self._viomi_partial:
                    _viomi_log.info("Viomi: complete map decoding restored")
                self._viomi_partial = False
                return result
            self._viomi_charger_retry_active = False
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
        self._viomi_charger_retry_active = False
        return result

from .base.model import VacuumApi, VacuumConfig
from .base.vacuum_v2 import BaseXiaomiCloudVacuumV2


class ViomiCloudVacuum(BaseXiaomiCloudVacuumV2):
    _viomi_map_data_parser: ViomiMapDataParser

    def __init__(self: Self, vacuum_config: VacuumConfig) -> None:
        super().__init__(vacuum_config)
        self._viomi_map_data_parser = ViomiMapDataParser(
            vacuum_config.palette,
            vacuum_config.sizes,
            vacuum_config.drawables,
            vacuum_config.image_config,
            vacuum_config.texts,
        )

    @staticmethod
    def vacuum_platform() -> VacuumApi:
        return VacuumApi.VIOMI

    @property
    def map_archive_extension(self: Self) -> str:
        return "zlib"

    @property
    def map_data_parser(self: Self) -> ViomiMapDataParser:
        return self._viomi_map_data_parser
