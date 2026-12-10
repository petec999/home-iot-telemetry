#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner-operated, immutable one-shot Viomi archival refresh bundle.

Maintenance Bridge installation entry name: install_archive_refresh_local.py.
Installed owner CLI: /config/viomi-map-manager/archive-refresh-v1/refresh_archive.py
No arguments, arbitrary commands, shell, background service, HA configuration
or navigation changes. This is not a new bridge execution endpoint. The owner
may explicitly run the installed fixed command from the existing SSH terminal.
Only the reviewed expiring advisory MQTT observation can be published.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path("/config/viomi-map-manager/archive-refresh-v1")
ENTRY = "publish_archival_floor_exact.py"
INSTALL_NAME = "install_archive_refresh_local.py"
RUN_NAME = "refresh_archive.py"
MIN_INTERVAL = 60
TIMEOUT = 180
MAX_OUTPUT = 16384
MAX_SOURCE = 128 * 1024
PINS = {
    "publish_archival_floor_exact.py": "eade6d5619d7100e2229298ea6013cc4c504c6f541b18a88cfe96619079a0b57",
    "observe_floor_identity_exact.py": "6824eb0eecd457a5fad2a73d7b746bfd57ff03388d26b9aad6f190459f4f84b2",
    "audit_fresh_native_baseline.py": "17bf7f29f2c71a1e47bfa1993e1cf10f8998643a9013c9c8b8d437f1de85c87c",
    "audit_fresh_scheme_semantics.py": "e5f35ec0dc163d938ef1b97fb529fe0ad89cea0109199c4d207a669265deb85f",
    "observe_floor_identity.py": "ef8074eebe3290d32d50a6320a365bd6720ba938aee7b89fe22743ca6b2a8b68",
    "compare_current_saved_floor.py": "0e52c20607e000ce897070cebbd318ea3dec9877d8ba2fcbd96a924993ce0536",
    "audit_scheme_grid_consistency.py": "b12cdb2521de9c5f8493680a942e8f889f3cf0867af00627ec7da052d46f2610",
    "audit_scheme_semantic_sections.py": "be35d7460346eba0f9a2bedfe47c8b10170b58ae2dd996aeead569d2c7894da0",
    "mqtt_floor_advisory.py": "185e380d1a3fd1b8120d2afd0380caa5e4cbaafd6d7a8ecbd6543ace0c228695",
    "native_mrpt.py": "ffc26d41902164a9f82d713d990aa61273b67dc8bef82cad11bfb80bc02464b4",
}
FORMAT = "viomi-owner-archive-refresh-v1"


def need(ok):
    if not ok:
        raise ValueError("Unqualified fixed archive refresh")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def trusted_dir(path, private=False):
    st = path.lstat()
    need(stat.S_ISDIR(st.st_mode) and not path.is_symlink() and
         path.resolve(strict=True) == path and st.st_uid == os.geteuid() and
         not stat.S_IMODE(st.st_mode) & (0o077 if private else 0o022))


def identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_mode, st.st_uid


def read_private(path, limit=MAX_SOURCE, private=True):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK |
                 getattr(os, "O_CLOEXEC", 0))
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and
             st.st_uid == os.geteuid() and 0 < st.st_size <= limit and
             not stat.S_IMODE(st.st_mode) & (0o077 if private else 0o022))
        raw = stream.read(st.st_size + 1)
        need(len(raw) == st.st_size and identity(st) ==
             identity(os.fstat(stream.fileno())) == identity(path.lstat()))
        return raw


def bundle_bytes(directory, *, installed, pins=PINS):
    trusted_dir(directory, private=installed)
    if installed:
        need(set(p.name for p in directory.iterdir()) == set(pins))
    out = {}
    for name, digest in pins.items():
        raw = read_private(directory / name, private=installed)
        need(sha(raw) == digest)
        out[name] = raw
    return out


def write_new(path, raw):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                 os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def install(source, destination, *, pins=PINS):
    """Install verified bytes once. No observer execution, reload or services."""
    trusted_dir(destination.parent)
    raw = read_private(source, private=False)
    files = bundle_bytes(source.parent, installed=False, pins=pins)
    if destination.exists() or destination.is_symlink():
        trusted_dir(destination, private=True)
        need(read_private(destination / RUN_NAME) == raw and
             bundle_bytes(destination / "bundle", installed=True, pins=pins) == files)
        return "already_installed"
    with tempfile.TemporaryDirectory(prefix=".archive-refresh-install-",
                                     dir=destination.parent) as tmp:
        stage = Path(tmp) / "release"
        stage.mkdir(mode=0o700)
        (stage / "bundle").mkdir(mode=0o700)
        write_new(stage / RUN_NAME, raw)
        for name, data in files.items():
            write_new(stage / "bundle" / name, data)
        need(bundle_bytes(stage / "bundle", installed=True, pins=pins) == files)
        fsync_dir(stage / "bundle")
        fsync_dir(stage)
        # Serialized bridge installations are expected; also prevent
        # replacement if the destination has appeared during preparation.
        need(not destination.exists() and not destination.is_symlink())
        os.rename(stage, destination)
        fsync_dir(destination.parent)
    return "installed"


def last_attempt(root):
    path = root / "last-attempt.json"
    try:
        raw = read_private(path, 256)
    except FileNotFoundError:
        return None
    obj = json.loads(raw)
    need(type(obj) is dict and set(obj) == {"attempt_epoch"} and
         type(obj["attempt_epoch"]) is int and obj["attempt_epoch"] > 0)
    return obj["attempt_epoch"]


def stamp(root, epoch):
    fd, filename = tempfile.mkstemp(prefix=".refresh-attempt-", dir=root)
    path = Path(filename)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(json.dumps({"attempt_epoch": epoch}).encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(path, root / "last-attempt.json")
        fsync_dir(root)
    finally:
        path.unlink(missing_ok=True)


def bounded_job(directory, *, timeout=TIMEOUT):
    """Run only the reviewed entry in a private verified-copy directory."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    need(type(token) is str and bool(token))
    env = {k: os.environ[k] for k in ("PATH", "LANG", "TZ", "HOME")
           if k in os.environ}
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    env["SUPERVISOR_TOKEN"] = token
    code = ('import runpy,sys; sys.path.insert(0,sys.argv[1]); '
            'sys.argv=[sys.argv[1]+"/publish_archival_floor_exact.py"]; '
            'runpy.run_module("publish_archival_floor_exact",run_name="__main__")')
    argv = [sys.executable, "-I", "-B", "-c", code, str(directory)]
    proc = subprocess.Popen(argv, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            start_new_session=True, close_fds=True)
    data = bytearray()
    deadline = time.monotonic() + timeout
    success = False
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Fixed refresh timed out")
                for key, _ in selector.select(min(remaining, .25)):
                    chunk = os.read(key.fd, 4096)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        break
                    data.extend(chunk)
                    if len(data) > MAX_OUTPUT:
                        raise ValueError("Oversized refresh response")
        rc = proc.wait(timeout=max(0.01, deadline - time.monotonic()))
        need(rc == 0)
        result = json.loads(data)
        success = True
        return result
    finally:
        if not success or proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if proc.poll() is None:
            proc.wait(timeout=10)
        if proc.stdout is not None:
            proc.stdout.close()


def safe_result(report):
    """Return no raw stdout, paths, IDs, private maps or nested payloads."""
    need(type(report) is dict and report.get("outcome") == "completed" and
         report.get("identity_evidence_method") == "exact_non_pose_sections_v2" and
         report.get("published") is True and
         report.get("archive_content_candidate") in ("parter", "pietro"))
    for key in ("physical_floor_confirmed", "firmware_map_write_authorized",
                "navigation_authorized", "floor_control_changed"):
        need(report.get(key) is False)
    for key in ("robot_commands", "robot_file_writes", "ha_config_writes"):
        need(type(report.get(key)) is int and report[key] == 0)
    count = report.get("scheme_vs_finished_changed_cells")
    gate = report.get("checkpoint_reference_gate_passed")
    need(type(count) is int and 0 <= count <= 2_000_000 and type(gate) is bool
         and (not gate or count == 0))
    p = report.get("publisher_result")
    need(type(p) is dict and p.get("result") == "published_readonly_advisory" and
         p.get("entity_id") == "sensor.viomi_archiwalny_kandydat_mapy" and
         p.get("archive_content_candidate") == report["archive_content_candidate"] and
         type(p.get("ttl_seconds")) is int and p["ttl_seconds"] == 180 and
         p.get("state_retained") is False and
         p.get("navigation_authorized") is False and
         p.get("floor_control_changed") is False and
         type(p.get("observed_at_epoch")) is int and p["observed_at_epoch"] > 0 and
         type(p.get("robot_commands")) is int and p["robot_commands"] == 0 and
         type(p.get("robot_map_file_writes")) is int and p["robot_map_file_writes"] == 0)
    return {"outcome": "completed", "archive_content_candidate": report["archive_content_candidate"],
            "scheme_vs_finished_changed_cells": count,
            "checkpoint_reference_gate_passed": gate,
            "observed_at_epoch": p["observed_at_epoch"], "ttl_seconds": 180,
            "mqtt_observation_published": True}


def refresh(root, *, pins=PINS, clock=time.time, job=bounded_job):
    trusted_dir(root, private=True)
    fd = os.open(root / "refresh.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW |
                 getattr(os, "O_CLOEXEC", 0), 0o600)
    with os.fdopen(fd, "r+b") as lock:
        st = os.fstat(lock.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and
             st.st_uid == os.geteuid() and stat.S_IMODE(st.st_mode) == 0o600 and
             identity(st) == identity((root / "refresh.lock").lstat()))
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"outcome": "busy", "mqtt_observation_published": False}
        now = int(clock())
        previous = last_attempt(root)
        need(now > 0 and (previous is None or now >= previous))
        if previous is not None and now - previous < MIN_INTERVAL:
            return {"outcome": "cooldown", "retry_after_seconds": MIN_INTERVAL - (now - previous),
                    "mqtt_observation_published": False}
        # Only run freshly verified *copies*, never arbitrary files from
        # the source directory. No download or general command interface.
        files = bundle_bytes(root / "bundle", installed=True, pins=pins)
        stamp(root, now)
        with tempfile.TemporaryDirectory(prefix="viomi-exact-refresh-") as tmp:
            work = Path(tmp)
            for name, raw in files.items():
                write_new(work / name, raw)
            need(bundle_bytes(work, installed=True, pins=pins) == files)
            result = safe_result(job(work))
            age = int(clock()) - result["observed_at_epoch"]
            need(0 <= age < result["ttl_seconds"])
            return result


def main():
    need(len(sys.argv) == 1)
    here = Path(__file__).resolve(strict=True)
    root = Path("/config").resolve(strict=True) / ROOT.relative_to("/config")
    need(root.parent.resolve(strict=True) == root.parent)
    if here.name == INSTALL_NAME:
        result = {"outcome": install(here, root),
                  "owner_cli": str(ROOT / RUN_NAME), "observer_executed": False}
    else:
        need(here.name == RUN_NAME and here.parent == root)
        result = refresh(root)
    print(json.dumps({"format": FORMAT, **result,
                      "physical_floor_confirmed": False,
                      "firmware_map_write_authorized": False,
                      "navigation_authorized": False,
                      "floor_control_changed": False,
                      "robot_commands": 0, "robot_file_writes": 0,
                      "ha_config_writes": 0}, allow_nan=False))
    return 0 if result["outcome"] in ("installed", "already_installed", "completed",
                                     "busy", "cooldown") else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(json.dumps({"format": FORMAT, "outcome": "refused",
                          "error_type": type(error).__name__,
                          "mqtt_publication_confirmed": False,
                          "physical_floor_confirmed": False,
                          "firmware_map_write_authorized": False,
                          "navigation_authorized": False,
                          "robot_commands": 0, "robot_file_writes": 0,
                          "ha_config_writes": 0}, allow_nan=False))
        raise SystemExit(2) from None
