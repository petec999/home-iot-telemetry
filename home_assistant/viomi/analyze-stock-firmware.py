#!/usr/bin/env python3
"""Offline analysis of the official Viomi V8 3.5.3_0017 OTA archive.

No connections to robot or HA API, no firmware installation, no execution
of firmware binaries. With --recover, uses bkcrack on the verified stock ZIP
and, if needed, downloads a SHA256-pinned official bkcrack release.
Output and recovered archive remain private in a new local directory.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

STOCK = "9f866f4b8c1d3163e49b17c336adc909"
DEFAULT = Path("/config/viomi-firmware/viomi.vacuum.v8-3.5.3_0017.bin")
MAX_IMAGE = 256 * 1024 * 1024
RELEASE = "1.8.1"
DIGESTS = {
    "x86_64": "45dc7d81adbaaad5c0aa2d8615ea920fd08b732fda1ea945504e0a3e8dc1d2ab",
    "aarch64": "b467cf681a5f3a4d69dbb4f9afd15955e4cbfe838100032fa7c5539fbddbacf7",
}
MD5_NAMES = {"ramdisk_sys_md5": "ramdisk_sys.tar.gz",
             "target_sys_md5": "target_sys.tar.gz",
             "verity_block_md5": "verity_block"}
MAP_TERMS = re.compile(rb"(?i)(map|slam|everest|relocat|localiz|room|segment|virtual.wall|forbid|no.go|laser|lidar)")
FOCUS = re.compile(rb"(?i)(get_map|set_map|set_newmap|set_resetmap|set_uploadmap|"
                   rb"cur_mapid|map_num|deal_map|remember_map|upload_map|"
                   rb"(load|save|restore|backup|read|write|persist|import|export|reset|delete|switch|recover).{0,30}(map|slam)|"
                   rb"(map|slam).{0,30}(load|save|restore|backup|file|path|read|write|persist|import|export|reset|delete|switch|recover)|"
                   rb"/mnt/UDISK|everest-server|DeviceMultiMap)")
SELECT = re.compile(r"(?i)(?:^|/)(?:RobotApp|everest-server|lib[^/]*(?:slam|map|everest)[^/]*|robotManager|[^/]*(?:map|slam|everest)[^/]*\.(?:ini|conf|sh|json|cfg))$")
PATHS = re.compile(r"(?i)(?:map|slam|everest|robotapp|robotmanager|localiz|udisk|rootfs|target_sys)")


def digest(path, kind="sha256"):
    h = hashlib.new(kind)
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def inventory(z):
    rows = []
    candidates = []
    for i in z.infolist():
        enc = bool(i.flag_bits & 1)
        traditional = enc and not i.flag_bits & 0x40 and i.compress_type != 99
        rows.append({"name": i.filename, "size": i.file_size,
                     "compressed_size": i.compress_size, "crc32": f"{i.CRC:08x}",
                     "method": i.compress_type, "flags": hex(i.flag_bits),
                     "encrypted": enc, "traditional_zipcrypto_candidate": traditional})
        name = MD5_NAMES.get(PurePosixPath(i.filename).name)
        if name:
            suffix = (name + "\n").encode()
            if (traditional and i.compress_type == zipfile.ZIP_STORED
                    and i.file_size == 34 + len(suffix)
                    and i.compress_size == i.file_size + 12):
                candidates.append((i.filename, suffix, 34))
    return rows, sorted(candidates, key=lambda x: -len(x[1]))


def get_bkcrack(work):
    installed = shutil.which("bkcrack")
    if installed:
        return installed
    arch = platform.machine()
    if arch not in DIGESTS:
        raise RuntimeError("Unsupported architecture; install bkcrack separately")
    name = f"bkcrack-{RELEASE}-Linux-{arch}.tar.gz"
    url = f"https://github.com/kimci86/bkcrack/releases/download/v{RELEASE}/{name}"
    with urllib.request.urlopen(url, timeout=40) as response:
        blob = response.read(4 * 1024 * 1024 + 1)
    if len(blob) > 4 * 1024 * 1024 or hashlib.sha256(blob).hexdigest() != DIGESTS[arch]:
        raise RuntimeError("bkcrack release SHA256 mismatch")
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as t:
        members = [m for m in t if m.isfile() and PurePosixPath(m.name).name == "bkcrack"]
        if len(members) != 1 or members[0].size > 8 * 1024 * 1024:
            raise RuntimeError("Unexpected release layout")
        binary = work / "bkcrack"
        binary.write_bytes(t.extractfile(members[0]).read())
    binary.chmod(0o700)
    try:
        p = subprocess.run([str(binary), "--help"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15)
    except OSError:
        raise RuntimeError("bkcrack cannot start (possibly musl/glibc mismatch)") from None
    if p.returncode:
        raise RuntimeError("bkcrack executable failed its startup check")
    return str(binary)


def recover(source, candidates, work, jobs, timeout):
    if not candidates:
        return None, {"status": "no_stored_md5_candidate"}
    exe = get_bkcrack(work)
    nice = shutil.which("nice")
    cmd = [nice, "-n", "10", exe] if nice else [exe]
    # The filename suffix is identical for text and binary md5sum output.
    # Do not assume the character at byte 33 is a space instead of '*'.
    entry, suffix, offset = candidates[0]
    plain = work / "known-suffix.bin"
    plain.write_bytes(suffix)
    print("Recovering stock ZIP offline from " + entry, file=__import__("sys").stderr, flush=True)
    try:
        p = subprocess.run(cmd + ["-C", str(source), "-c", entry, "-p", str(plain),
                                  "-o", str(offset), "-j", str(jobs)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, {"status": "time_limit", "entry": entry}
    matches = re.findall(r"(?im)^\s*([0-9a-f]{8})\s+([0-9a-f]{8})\s+([0-9a-f]{8})\s*$", p.stdout)
    if not matches:
        return None, {"status": "no_keys_found", "entry": entry, "returncode": p.returncode}
    dest = work / "stock-0017-decrypted.zip"
    p = subprocess.run(cmd + ["-C", str(source), "-k", *matches[-1], "-D", str(dest)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    if p.returncode or not dest.is_file():
        return None, {"status": "archive_decryption_failed", "returncode": p.returncode}
    with zipfile.ZipFile(dest) as z:
        if any(i.flag_bits & 1 for i in z.infolist()) or z.testzip() is not None:
            return None, {"status": "crc_or_encryption_verification_failed"}
        # Also validate the embedded md5sum records against their target files.
        checks = verify_payloads(z)
        if not checks or not all(checks.values()):
            return None, {"status": "payload_md5_verification_failed", "checks": checks}
    return dest, {"status": "verified_decrypted", "archive": str(dest), "payload_md5": checks}


def verify_payloads(z):
    names = {PurePosixPath(i.filename).name: i for i in z.infolist() if not i.is_dir()}
    checks = {}
    for control, target in MD5_NAMES.items():
        if control not in names or target not in names or names[control].file_size > 256:
            checks[target] = False
            continue
        value = z.read(names[control])
        m = re.fullmatch(rb"([0-9a-fA-F]{32}) [ *]" + re.escape(target.encode()) + rb"\r?\n?", value)
        if not m:
            checks[target] = False
            continue
        h = hashlib.md5()
        with z.open(names[target]) as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        checks[target] = h.hexdigest() == m[1].decode().lower()
    return checks


def strings_report(data):
    terms = set()
    related = set()
    for m in re.finditer(rb"[\x20-\x7e]{4,}", data):
        s = m.group()[:400]
        if FOCUS.search(s):
            terms.add(s.decode("ascii"))
        elif MAP_TERMS.search(s):
            related.add(s.decode("ascii"))
    return {"focus": sorted(terms)[:250], "other_map_strings": sorted(related)[:100],
            "focus_count": len(terms), "other_map_count": len(related)}


def copy_bounded(src, dst, size):
    if not 0 <= size <= MAX_IMAGE:
        raise ValueError("Image too large")
    with dst.open("xb") as f:
        remaining = size
        while remaining:
            chunk = src.read(min(1024 * 1024, remaining))
            if not chunk:
                raise ValueError("Unexpected end of image")
            f.write(chunk)
            remaining -= len(chunk)


def scan_squashfs(path):
    exe = shutil.which("unsquashfs")
    if not exe:
        return {"status": "unsquashfs_missing", "image": str(path)}
    p = subprocess.run([exe, "-processors", "1", "-ls", str(path)],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    if p.returncode:
        return {"status": "listing_failed", "returncode": p.returncode}
    names = [s.removeprefix("squashfs-root/") for s in p.stdout.decode(errors="replace").splitlines()
             if s.startswith("squashfs-root/")]
    selected = [s for s in names if SELECT.search(s) and not re.search(r"[\x00-\x1f*?\[\]]", s)]
    result = {"status": "listed", "file_count": len(names), "matching_paths": [s for s in names if PATHS.search(s)][:150],
              "selected_files": {}}
    for name in selected[:30]:
        # Only read file content via unsquashfs. Do not mount or execute.
        with tempfile.TemporaryFile() as output:
            p = subprocess.run([exe, "-processors", "1", "-cat", str(path), name],
                               stdout=output, stderr=subprocess.DEVNULL, timeout=90)
            if p.returncode or output.tell() > 32*1024*1024:
                result["selected_files"][name] = {"status":"read_failed_or_too_large"}
                continue
            output.seek(0)
            data = output.read()
            result["selected_files"][name] = {"bytes":len(data), **strings_report(data)}
    return result


def scan_archive(path, work):
    report = {"payload_md5": {}, "tar_members": {}, "images": [], "selected_files": {}}
    with zipfile.ZipFile(path) as z:
        report["payload_md5"] = verify_payloads(z)
        if not all(report["payload_md5"].values()):
            raise ValueError("Cannot analyze a package with incorrect payload checksums")
        for info in z.infolist():
            if PurePosixPath(info.filename).name not in ("target_sys.tar.gz", "ramdisk_sys.tar.gz"):
                continue
            members = []
            report["tar_members"][info.filename] = members
            total = 0
            with z.open(info) as payload, tarfile.open(fileobj=payload, mode="r|gz") as tar:
                for m in tar:
                    total += max(0, m.size)
                    if total > 512*1024*1024 or len(members) > 5000:
                        raise ValueError("Unexpected TAR expansion")
                    members.append({"name":m.name,"bytes":m.size})
                    if not m.isfile():
                        continue
                    src = tar.extractfile(m)
                    if not src:
                        continue
                    # Keep candidate filesystem images under generated names;
                    # never extract paths or symlinks specified by the firmware.
                    if re.search(r"(?i)(rootfs|usr\.img|extend|\.squashfs|\.fex)", PurePosixPath(m.name).name) and m.size > 4096:
                        out = work / ("image-%02d.bin" % len(report["images"]))
                        copy_bounded(src,out,m.size)
                        with out.open("rb") as f:
                            magic=f.read(4)
                        row={"member":m.name,"file":str(out),"bytes":m.size,
                             "sha256":digest(out),"magic":magic.hex()}
                        if magic in (b"hsqs",b"sqsh"):
                            row["filesystem"]=scan_squashfs(out)
                        report["images"].append(row)
                    elif SELECT.search(m.name) and m.size <= 32*1024*1024:
                        report["selected_files"][m.name]=strings_report(src.read())
    return report


def self_test():
    assert len(b"ramdisk_sys.tar.gz\n")==19
    assert len(b"target_sys.tar.gz\n")==18
    assert len(b"verity_block\n")==13
    assert "set_newmap" in strings_report(b"\0set_newmap\0get_map\0")["focus"]
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"fixture.zip"
        with zipfile.ZipFile(path,"w") as z:
            for name,target in MD5_NAMES.items():
                data=(target+" test").encode()
                z.writestr(target,data)
                z.writestr(name,hashlib.md5(data).hexdigest()+"  "+target+"\n")
        with zipfile.ZipFile(path) as z:
            assert all(verify_payloads(z).values())
            rows,candidates=inventory(z)
            assert not candidates
            i=z.getinfo("ramdisk_sys_md5")
            i.flag_bits=1
            i.compress_size+=12
            _,candidates=inventory(z)
            assert candidates==[("ramdisk_sys_md5",b"ramdisk_sys.tar.gz\n",34)]
            i.compress_type=zipfile.ZIP_DEFLATED
            assert not inventory(z)[1]
    print("PASS: known suffix, ZIP metadata, checksum records, strings filter")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--file",type=Path,default=DEFAULT)
    p.add_argument("--recover",action="store_true")
    p.add_argument("--decrypted",type=Path,help="Analyze an already decrypted, checksum-verified copy")
    p.add_argument("--jobs",type=int,choices=(1,2,3,4),default=2)
    p.add_argument("--timeout",type=int,default=1200)
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test:
        self_test()
        return
    os.umask(0o077)
    source=args.file.resolve()
    if digest(source,"md5")!=STOCK:
        p.error("Stock firmware MD5 mismatch; refused")
    with zipfile.ZipFile(source) as z:
        rows,candidates=inventory(z)
    result={"stock_md5_verified":True,"architecture":platform.machine(),
            "entries":rows,"known_plaintext_candidates":[{"entry":x,"offset":o,"bytes":len(s)} for x,s,o in candidates],
            "robot_accessed":False,"firmware_modified":False}
    print(json.dumps(result,indent=2),flush=True)
    if not args.recover and not args.decrypted:
        return
    work=Path(tempfile.mkdtemp(prefix="offline-analysis-",dir=source.parent))
    result["work_dir"]=str(work)
    try:
        if args.decrypted:
            decrypted=args.decrypted.resolve()
            result["recovery"]={"status":"provided_copy"}
        else:
            decrypted, result["recovery"]=recover(source,candidates,work,args.jobs,args.timeout)
        if decrypted:
            result["analysis"]=scan_archive(decrypted,work)
    except (OSError,ValueError,RuntimeError,zipfile.BadZipFile,tarfile.TarError,subprocess.SubprocessError) as e:
        result["error"]={"type":type(e).__name__,"message":str(e)[:250]}
    report=work/"analysis.json"
    report.write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
    print("Report:",report)


if __name__=="__main__":
    main()
