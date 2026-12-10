#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bounded offline checkpoint writer/reader callsites in stock V8 0017.

Only the previously stored factory everest-server ZIP member is read.
No extraction, execution of ELF, robot/HA API, new firmware download or map
access. Addresses are leads from previous static research, not verified
function identities or bounds. Raw words returned are public factory code.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import struct
import zipfile

from trace_stock_room_dispatch import ELF32ARM
import arm_relative_room_xrefs as relative
import arm_room_call_windows as calls

ARCHIVE = Path("/config/viomi-firmware/viomi-native-analysis.zip")
MEMBER = "usr/sbin/everest-server"
EXPECTED = "fdcf17c5205c558739743ec7beb84465034226b21da41e54ccf1024ba3ba4d09"
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_BINARY = 48 * 1024 * 1024
MAX_HITS = 12
MAX_WINDOW = 3072
MAX_REPORT = 30000
# Candidate starts from the 3 December static firmware study. Adjacent known
# starts are hard upper bounds only, not proof of actual function endings.
WINDOWS = {
    "load_scheme_candidate": (0x4e2a40, 0x4e2bc0),
    "load_slam_candidate": (0x4e6bb0, 0x4e76bc),
    "load_finished_candidate": (0x4e76bc, 0x4e7be4),
    "save_slam_candidate": (0x4e7be4, 0x4e7dac),
    "save_finished_candidate": (0x4e7dac, 0x4e81ac),
}
TERMS = {
    "finished_grid": "carto_slam.data",
    "finished_resume": "resume_data.info",
    "unfinished_grid": "unfinished_carto_slam.data",
    "unfinished_resume": "unfinished_data.info",
    "scheme": "scheme_data.info",
}
PREFIXES = ("", "log/", "/mnt/UDISK/log/", "/data/log/", "%s/", "%s/log/")


class AuditRefusal(ValueError):
    """Machine-readable fixed-stage refusal; never include private paths."""
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def need(ok, reason="unqualified_evidence"):
    if not ok:
        raise AuditRefusal(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_archive(path):
    # The HA /config root alias is expected, but no nested symlink is allowed.
    root = Path("/config").resolve(strict=True)
    fixed = root / path.relative_to("/config")
    need(fixed.resolve(strict=True) == fixed, "archive_path_not_canonical")
    fd = os.open(fixed, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK |
                 getattr(os, "O_CLOEXEC", 0))
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and
             0 < st.st_size <= MAX_ARCHIVE, "archive_file_metadata_or_size")
        raw = stream.read(st.st_size + 1)
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_mode)
        need(len(raw) == st.st_size and identity(st) ==
             identity(os.fstat(stream.fileno())) == identity(fixed.lstat()),
             "archive_changed_while_reading")
    return raw


def verified_binary(raw, *, expected=EXPECTED):
    need(type(raw) is bytes and 0 < len(raw) <= MAX_ARCHIVE, "zip_size")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries = z.infolist()
        need(0 < len(entries) <= 64 and
             len({i.filename for i in entries}) == len(entries), "zip_member_inventory")
        need(any(i.filename == MEMBER for i in entries), "pinned_member_missing")
        info = z.getinfo(MEMBER)
        need(not info.is_dir() and not info.flag_bits & 1 and
             info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and
             stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG) and
             52 <= info.file_size <= MAX_BINARY, "pinned_member_metadata_or_size")
        with z.open(info) as stream:
            binary = stream.read(info.file_size + 1)
        need(len(binary) == info.file_size, "pinned_member_length")
        need(sha(binary) == expected, "pinned_member_sha256_mismatch")
    return binary


def literal_targets(elf, terms=TERMS):
    """Use only fixed exact NUL literals, never infer an arbitrary path."""
    found = {}
    targets = defaultdict(set)
    for label, term in terms.items():
        endings = ("", "%d", "%u", "%ld") if label == "scheme" else ("",)
        addresses = set()
        for prefix in PREFIXES:
            for ending in endings:
                addresses.update(elf.exact_literals(prefix + term + ending))
        need(len(addresses) <= 64, "literal_address_limit")
        found[label] = sorted(addresses)
        for address in addresses:
            targets[address].add(label)
    return found, targets


def owner_label(elf, pc, windows):
    # A containing research window is not a verified enclosing function.
    matches = [label for label, (a, b) in windows.items() if a <= pc < b]
    return matches[0] if len(matches) == 1 else None


def scan(elf, windows=WINDOWS, terms=TERMS):
    """One bounded A32 word scan: literal-load and direct callsite candidates."""
    need(type(elf) is ELF32ARM and 1 <= len(windows) <= 12)
    starts = {a: name for name, (a, _) in windows.items()}
    need(len(starts) == len(windows))
    literals, targets = literal_targets(elf, terms)
    lows = {addr & 65535 for addr in targets}
    refs = {label: [] for label in terms}
    ref_counts = dict.fromkeys(terms, 0)
    callers = {label: [] for label in windows}
    call_counts = dict.fromkeys(windows, 0)
    ref_window_counts = {k: dict.fromkeys(windows, 0) for k in terms}
    call_window_counts = {k: dict.fromkeys(windows, 0) for k in windows}

    def reference(pc, target, kind):
        for label in sorted(targets.get(target, ())):
            ref_counts[label] += 1
            owner = owner_label(elf, pc, windows)
            if owner is not None:
                ref_window_counts[label][owner] += 1
            if len(refs[label]) < MAX_HITS:
                refs[label].append({"site": hex(pc), "kind": kind,
                    "within_candidate_window": owner_label(elf, pc, windows)})

    for seg in elf.segments:
        if not seg.flags & 1:
            continue
        lo = seg.offset + ((-seg.address) % 4)
        hi = lo + max(0, (seg.offset + seg.length - lo) // 4) * 4
        for i, (word,) in enumerate(struct.iter_unpack("<I", memoryview(elf.raw)[lo:hi])):
            pc = seg.address + lo - seg.offset + 4*i
            # A32 BL or B to one of the known candidate starts.
            if word >> 28 != 15 and word & 0x0e000000 == 0x0a000000:
                b = calls.decode_a32_branch(word, pc)
                if b and b["destination"] in starts:
                    label = starts[b["destination"]]
                    call_counts[label] += 1
                    owner = owner_label(elf, pc, windows)
                    if owner is not None:
                        call_window_counts[label][owner] += 1
                    if len(callers[label]) < MAX_HITS:
                        callers[label].append({"site": hex(pc), "kind": b["kind"],
                            "condition": b["condition"],
                            "within_candidate_window": owner_label(elf, pc, windows)})
            if word >> 28 != 14:
                continue
            # Absolute pointer loaded through a PC-relative literal pool.
            load = relative.a32_literal_address(word, pc)
            if load is not None:
                value = relative.u32(elf, load[1])
                if value in targets:
                    reference(pc, value, "a32_ldr_literal_pointer")
            adr = relative.a32_adr(word, pc)
            if adr is not None and adr[1] in targets:
                reference(pc, adr[1], "a32_adr")
            if word & 0x0ff00000 != 0x03000000:
                continue
            low = relative.a32_mov_half(word)
            if low is None or low[2] not in lows:
                continue
            for n in range(1, 6):
                q = pc + n*4
                if q+4 > seg.address+seg.length:
                    break
                follow = relative.u32(elf, q)
                if follow is None:
                    break
                high = relative.a32_mov_half(follow)
                if high and high[1] == low[1]:
                    if high[0] and follow >> 28 == 14:
                        target = (high[2] << 16) | low[2]
                        if target in targets:
                            reference(pc, target, "a32_movw_movt_candidate")
                    break

    return {
        "literal_evidence": {k: {"exact_literal_count": len(literals[k]),
            "a32_reference_candidates": refs[k], "reference_count": ref_counts[k],
            "truncated": ref_counts[k] > len(refs[k]),
            "candidate_window_counts": ref_window_counts[k]} for k in terms},
        "direct_entry_references": {k: {"count": call_counts[k],
            "sites": callers[k], "truncated": call_counts[k] > len(callers[k]),
            "candidate_caller_window_counts": call_window_counts[k]}
            for k in windows},
        "all_indirect_or_thumb_paths_resolved": False,
    }


def window(elf, start, end):
    need(type(start) is int and type(end) is int and start % 4 == end % 4 == 0
         and 0 < end-start <= MAX_WINDOW)
    owners = [s for s in elf.segments if s.flags & 1 and
              s.address <= start and end <= s.address+s.length]
    need(len(owners) == 1)
    seg = owners[0]
    offset = seg.offset + start - seg.address
    raw = elf.raw[offset:offset+end-start]
    need(len(raw) == end-start)
    # Exact bytes for local disassembly; no assertion of execution or extent.
    return {"start": hex(start), "end_exclusive": hex(end),
            "words_le_hex": raw.hex(), "exact_function_bounds_verified": False}


def analyze(binary):
    need(sha(binary) == EXPECTED, "analysis_binary_sha256_mismatch")
    elf = ELF32ARM(binary)
    names = ("loadSchemeSlamData", "loadSlamData", "loadFinishedSlamData",
             "saveSlamData", "saveFinishedSlamData")
    symbol_evidence = {}
    for (label, (start, _)), name in zip(WINDOWS.items(), names):
        matches = [s for s in elf.function_symbols if name in s.name]
        symbol_evidence[label] = {"matching_name_symbol_count": len(matches),
            "candidate_start_has_matching_defined_symbol": any(s.address == start for s in matches)}
    candidate_windows = {}
    for label, bounds in WINDOWS.items():
        try:
            candidate_windows[label] = window(elf, *bounds)
        except AuditRefusal:
            raise AuditRefusal("candidate_window_unqualified_" + label) from None
    return {"format": "viomi-stock-checkpoint-callsite-audit-v2",
            "outcome": "completed",
            "defined_symbol_evidence": symbol_evidence,
            "factory_binary_sha_verified": True,
            "candidate_windows": candidate_windows,
            **scan(elf),
            "runtime_write_order_verified": False,
            "checkpoint_lifecycle_verified": False,
            "writer_isolation_verified": False,
            "persistence_verified": False,
            "firmware_map_write_authorized": False,
            "navigation_authorized": False,
            "firmware_executed": False, "robot_commands": 0,
            "map_file_writes": 0, "ha_config_writes": 0}



def bounded_report(result):
    """Preserve exact windows and counts; trim only optional site samples."""
    result["sample_lists_reduced_for_output_limit"] = False
    def encode():
        return json.dumps(result, separators=(",", ":"), allow_nan=False)
    encoded = encode()
    if len(encoded.encode()) <= MAX_REPORT:
        return encoded
    result["sample_lists_reduced_for_output_limit"] = True
    for limit in (4, 1, 0):
        for row in result["literal_evidence"].values():
            row["a32_reference_candidates"] = row["a32_reference_candidates"][:limit]
            row["truncated"] = row["reference_count"] > len(row["a32_reference_candidates"])
        for row in result["direct_entry_references"].values():
            row["sites"] = row["sites"][:limit]
            row["truncated"] = row["count"] > len(row["sites"])
        encoded = encode()
        if len(encoded.encode()) <= MAX_REPORT:
            return encoded
    raise AuditRefusal("report_size_after_sample_reduction")


FAILURES = (OSError, ValueError, TypeError, KeyError, struct.error,
            zipfile.BadZipFile, RuntimeError)


def run():
    stage = "archive_first_read"
    try:
        raw = read_archive(ARCHIVE)
        stage = "verify_zip_and_pinned_member"
        binary = verified_binary(raw)
        stage = "parse_elf_and_scan"
        result = analyze(binary)
        stage = "archive_recheck"
        need(read_archive(ARCHIVE) == raw, "archive_changed_during_analysis")
        stage = "encode_report"
        return 0, bounded_report(result)
    except FAILURES as error:
        # Only fixed labels and exception class are emitted. Never error text,
        # filenames from the ZIP, observed hashes, or raw private data.
        result = {
            "format": "viomi-stock-checkpoint-callsite-audit-v2",
            "outcome": "refused",
            "failed_stage": stage,
            "reason": error.reason if isinstance(error, AuditRefusal) else "stage_exception",
            "error_type": type(error).__name__,
            "firmware_executed": False, "robot_commands": 0,
            "map_file_writes": 0, "ha_config_writes": 0,
            "firmware_map_write_authorized": False,
            "navigation_authorized": False,
        }
        return 2, json.dumps(result, separators=(",", ":"), allow_nan=False)


def main():
    code, report = run()
    print(report)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
