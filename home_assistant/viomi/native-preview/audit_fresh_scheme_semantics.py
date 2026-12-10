#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Fresh two-pass native scheme audit; exact serialized section comparisons.

Only the already authorized read-only collector and pinned reference archives
are used. No new transport, robot commands, native writes, HA writes or raw
map exports. Raw serialized sections remain local to the audit process.
"""
from __future__ import annotations

import struct
import audit_fresh_native_baseline as baseline
import audit_scheme_semantic_sections as semantic

CATALOGUE = "log/customer_map_list_path.plan"
SECTION_NAMES = ("header", "grid", "pose_1", "pose_2", "pose_list",
                 "areas", "walls", "doors", "extra_pose_list", "footer")
POSE_SECTIONS = frozenset(("pose_1", "pose_2"))


def scheme_sections(raw, decoder):
    """Walk the pinned grammar to capture exact contiguous byte ranges."""
    reader = decoder.Reader(raw)
    sections = {}

    def record(name, parse):
        begin = reader.pos
        parse()
        baseline.need(reader.pos > begin)
        sections[name] = raw[begin:reader.pos]

    def header():
        reader.header("CSchemeData", (1,))
        reader.num("2I")

    def collection(parser):
        for _ in range(reader.count()):
            parser(reader)

    record("header", header)
    record("grid", lambda: decoder.grid(reader))
    record("pose_1", lambda: decoder.pose(reader))
    record("pose_2", lambda: decoder.pose(reader))
    for name, parser in (
        ("pose_list", decoder.pose),
        ("areas", decoder.area),
        ("walls", decoder.native_wall),
        ("doors", decoder.candidate_door),
        ("extra_pose_list", decoder.pose),
    ):
        record(name, lambda parser=parser: collection(parser))
    record("footer", reader.end)
    reader.finish()
    baseline.need(tuple(sections) == SECTION_NAMES and
                  b"".join(sections.values()) == raw)
    return sections


def compare(observed, archived, decoder):
    current = baseline.unique_scheme(observed)
    saved = baseline.unique_scheme(archived)
    same_member = (
        len([k for k in observed if baseline.SCHEME.fullmatch(k)]) == 1
        and len([k for k in archived if baseline.SCHEME.fullmatch(k)]) == 1
        and {k for k in observed if baseline.SCHEME.fullmatch(k)} ==
            {k for k in archived if baseline.SCHEME.fullmatch(k)})
    catalogue_equal = (CATALOGUE in observed and CATALOGUE in archived
                       and observed[CATALOGUE] == archived[CATALOGUE])
    result = {
        "same_scheme_member": same_member,
        "catalogue_byte_identical": catalogue_equal,
        "status": "unsupported_full_grammar",
        "raw_section_comparison_complete": False,
        "only_two_top_level_pose_sections_differ": False,
        "static_archival_association_supported": False,
        "physical_floor_verified": False,
        "firmware_map_write_authorized": False,
        "navigation_authorized": False,
    }
    if current is None or saved is None:
        return {**result, "status": "missing_or_ambiguous_scheme"}
    try:
        sem = semantic.parse_full_sections(current, saved, decoder)
        if sem["status"] != "recognized_complete_reconstructed_grammar":
            return result
        a, b = scheme_sections(current, decoder), scheme_sections(saved, decoder)
        equal = {k: a[k] == b[k] for k in SECTION_NAMES}
        changed = [k for k in SECTION_NAMES if not equal[k]]
        static_equal = all(equal[k] for k in SECTION_NAMES if k not in POSE_SECTIONS)
        # Compare *raw* serialized static sections, not only decoded floats.
        # A match is archive association evidence, never runtime proof.
        return {
            **result,
            "status": "complete_reconstructed_grammar",
            "raw_section_comparison_complete": True,
            "raw_sections_equal": equal,
            "changed_sections": changed,
            "decoded_section_evidence": sem,
            "only_two_top_level_pose_sections_differ":
                bool(changed) and set(changed) <= POSE_SECTIONS,
            "static_archival_association_supported":
                same_member and catalogue_equal and static_equal,
            "pose_runtime_semantics_proven": False,
            "native_schema_corruption_proven": False,
        }
    except (ValueError, KeyError, TypeError, IndexError, OverflowError,
            UnicodeError, AttributeError, struct.error):
        return result


def main():
    # Bridge verifies the immutable source SHA of each staged module.
    import native_mrpt
    baseline.main(section_compare=lambda a, b: compare(a, b, native_mrpt))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, TypeError, KeyError,
            ImportError, AttributeError, struct.error):
        raise SystemExit("ERROR: fresh scheme audit refused; no native write") from None
