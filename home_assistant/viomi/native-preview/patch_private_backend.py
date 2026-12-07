#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Idempotently extend ONLY the existing installed native-preview renderer.

Do not touch Floor Control, map files, robot commands, cloud map or card JS.
On missing/mismatched private labels fall back to original grayscale PNG.
"""
import hashlib

BASELINE_SHA256 = "d8f84d28ce1672afef268cd4236cb806064f722fd8d7c4fbd55871a9a4490f95"
MARKER = "# VIOMI_PRIVATE_NAMES_HOOK_V1"
EXISTING = '    png = _png(pixels, grid["width"], grid["height"])'
INSERT = """    png = _png(pixels, grid["width"], grid["height"])
    # VIOMI_PRIVATE_NAMES_HOOK_V1. Display-only optional private overlay.
    if floor in ("parter", "pietro"):
        try:
            from importlib.util import spec_from_file_location, module_from_spec
            hook = Path("/config/viomi-map-manager/private_named_hook.py")
            if hook.is_file() and not hook.is_symlink():
                spec = spec_from_file_location("viomi_private_named_hook", hook)
                mod = module_from_spec(spec)
                spec.loader.exec_module(mod)
                replacement = mod.matching_png(floor, map_id, checksum)
                if replacement is not None:
                    png = replacement
        except Exception as error:
            # Names are optional visual metadata. Never prevent native map
            # identity verification or robot operation due to a display error.
            print("Viomi private name preview: grayscale fallback", type(error).__name__, flush=True)"""


def apply(source: bytes):
    if MARKER.encode() in source:
        if source.count(MARKER.encode()) != 1 or INSERT.encode() not in source:
            raise ValueError("Incomplete or unexpected existing named preview patch")
        return source
    if hashlib.sha256(source).hexdigest() != BASELINE_SHA256:
        raise ValueError("Installed native renderer differs from reviewed baseline")
    original=EXISTING.encode()
    if source.count(original)!=1:
        raise ValueError("Expected exactly one native image publication path")
    patched=source.replace(original,INSERT.encode(),1)
    compile(patched,"viomi_native_preview.py","exec")
    return patched
