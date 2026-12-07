"""Render Floor Control's validated, stationary MRPT capture for the HA media browser."""
import hashlib
import math
import os
from pathlib import Path
import re
import secrets
import struct
import zlib

MEDIA_DIR = Path("/media/viomi-native-preview")
GRID_PATH = "mnt/UDISK/log/carto_slam.data"
HEADER = b"\x93COccupancyGridMap2D\x05"
DIMENSIONS = struct.Struct("<BII5f")
MAX_CELLS = 8 * 1024 * 1024


def _f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _reference_gray(byte):
    # MRPT 1.5.7's 8-bit log-odds reference rendering.
    signed = byte if byte < 128 else byte - 256
    probability = _f32(1.0 / (1.0 + math.exp(-max(-127, signed) / 16.0)))
    return int(_f32(255.0 * probability))


REFERENCE_LUT = bytes(_reference_gray(byte) for byte in range(256))


def _cells(data, grid):
    offset = len(HEADER)
    if not data.startswith(HEADER) or len(data) < offset + DIMENSIONS.size:
        raise ValueError("Nieobsługiwany format natywnej siatki")
    bits, width, height, *frame = DIMENSIONS.unpack_from(data, offset)
    if (bits != 8 or width != grid["width"] or height != grid["height"]
            or not 0 < width <= 16384 or not 0 < height <= 16384
            or width * height > MAX_CELLS or frame != grid["bounds_and_resolution_raw"]):
        raise ValueError("Nagłówek siatki nie zgadza się z raportem")
    start = offset + DIMENSIONS.size
    pixels = data[start:start + width * height]
    if len(pixels) != width * height or hashlib.sha256(pixels).hexdigest() != grid["cells_sha256"]:
        raise ValueError("Suma komórek nie zgadza się z raportem")
    return pixels


def _bounds(cells, width, height):
    left, low, right, high = width, height, 0, 0
    for y in range(height):
        row = cells[y*width:(y+1)*width]
        tail = row.rstrip(b"\0")
        if tail:
            left = min(left, width - len(row.lstrip(b"\0")))
            right = max(right, len(tail))
            low = min(low, y)
            high = y + 1
    if high <= low:
        return None
    pad = max(2, math.ceil(0.05 * max(right - left, high - low)))
    return max(0, left-pad), max(0, low-pad), min(width, right+pad), min(height, high+pad)


def _chunk(tag, payload):
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload))


def _png(cells, width, height):
    box = _bounds(cells, width, height)
    left, low, right, high = box or (0, 0, width, height)
    # MRPT's stored Y axis increases upwards. Every displayed pixel is one native cell.
    scanlines = bytearray()
    for y in range(high - 1, low - 1, -1):
        offset = y * width
        scanlines.append(0)
        scanlines.extend(cells[offset + left:offset + right].translate(REFERENCE_LUT))
    header = struct.pack(">IIBBBBB", right - left, high - low, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(scanlines)) + _chunk(b"IEND", b""))


def publish(floor, capture, files, archive=None, directory=MEDIA_DIR):
    """Called after fc.validate on both inventories. Return the SHA after the PNG is available."""
    if floor == "candidate":
        if archive is not None:
            raise ValueError("Kandydat ma nieoczekiwane przypisanie")
    elif floor not in ("parter", "pietro") or archive is None or archive["floor_label_user_supplied"] != floor:
        raise ValueError("Nieznana kondygnacja")
    if capture["transport"] != "authorized-ssh" or capture["matching_read_passes"] != 2:
        raise ValueError("Brak dwóch zgodnych odczytów z robota")
    current = capture["analysis"]["candidate_validation"]
    map_id = current["map_id"]
    grid = current["finished_grid"]
    checksum = grid["cells_sha256"]
    if (type(map_id) is not int or not 0 < map_id <= 4294967295
            or re.fullmatch("[0-9a-f]{64}", checksum) is None
            or current["scheme_matches_finished_grid"] is not True):
        raise ValueError("Niespójny odczyt schematu i siatki")
    if archive is not None:
        saved = archive["analysis"]["candidate_validation"]
        if (saved["map_id"] != map_id or any(grid[k] != saved["finished_grid"][k] for k in
                ("width", "height", "bounds_and_resolution_raw", "cells_sha256"))):
            raise ValueError("Bieżący obraz nie odpowiada zapisanej kondygnacji")
    pixels = _cells(files[GRID_PATH], grid)
    png = _png(pixels, grid["width"], grid["height"])

    # The directory contains only generated PNGs. Core and the add-on can have different UIDs.
    directory.mkdir(mode=0o755, exist_ok=True)
    dir_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchmod(dir_fd, 0o755)
        name = f"{floor}-{map_id}-{checksum}.png"
        temporary = ".grid-" + secrets.token_hex(12)
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=dir_fd)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(png)
                stream.flush()
                os.fchmod(stream.fileno(), 0o644)
                os.fsync(stream.fileno())
            # Replace the directory entry without opening a preexisting file or following a symlink.
            os.replace(temporary, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
            os.fsync(dir_fd)
        finally:
            try:
                os.unlink(temporary, dir_fd=dir_fd)
            except FileNotFoundError:
                pass
    finally:
        os.close(dir_fd)
    return checksum
