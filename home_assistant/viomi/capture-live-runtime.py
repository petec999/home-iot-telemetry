#!/usr/bin/env python3
"""Read-only Viomi V8 runtime evidence. Never accesses tokens, passwords or maps."""
import hashlib
import json
import re
import shlex
import subprocess
import zipfile
import os
from pathlib import Path
from datetime import datetime, timezone

OUT = Path('/tmp/viomi-live-runtime.zip')
KEY = '/config/.viomi-ssh/id_rsa'
SSH = ['ssh', '-F', '/dev/null', '-T', '-i', KEY,
       '-o', 'IdentitiesOnly=yes', '-o', 'BatchMode=yes',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=8',
       '-o', 'HostKeyAlgorithms=+ssh-rsa', '-o', 'PubkeyAcceptedAlgorithms=+ssh-rsa',
       '-o', 'MACs=+hmac-sha1', 'root@192.168.1.129', 'sh -s']
NAMES = ('RobotApp', 'everest-server', 'Monitor')
FILES = ('/usr/sbin/RobotApp', '/usr/sbin/everest-server', '/usr/sbin/Monitor',
         '/usr/lib/libmrpt-maps.so', '/usr/lib/libmrpt-slam.so',
         '/usr/lib/libmrpt-base.so', '/etc/init.d/robotManager')
MAX = 64 * 1024 * 1024
META = r'''LC_ALL=C; export LC_ALL
printf 'IDENT\t'; id -u
printf 'MAC\t'; cat /sys/class/net/wlan0/address
printf 'BOOT\t'; cat /proc/sys/kernel/random/boot_id
for d in /usr /overlay/usr /mnt/UDISK /mnt/UDISK/log /mnt/UDISK/config /data; do
    ls -lidL "$d" 2>/dev/null || true
done
awk '$2=="/usr" || $2=="/" || $2=="/overlay" || $2=="/secret" || $2=="/mnt/UDISK" {print "MOUNT\t"$1"\t"$2"\t"$3}' /proc/mounts
for p in /proc/[0-9]*; do
    [ -r "$p/comm" ] || continue
    IFS= read -r n < "$p/comm" || continue
    case "$n" in RobotApp|everest-server|Monitor) ;; *) continue;; esac
    target=$(readlink "$p/exe" 2>/dev/null || printf unknown)
    printf 'PROC\t%s\t%s\t%s\n' "$n" "$p" "$target"
    printf 'STAT\t%s\t' "$p"; cat "$p/stat" 2>/dev/null
    ls -lidL "$p/exe" 2>/dev/null || true
    if [ -r "$p/maps" ]; then
        awk '/\/libmrpt-(maps|slam|base)\.so/ {print "LIB\t"$NF}' "$p/maps" | sort -u
    fi
done
for f in /usr/sbin/RobotApp /usr/sbin/everest-server /usr/sbin/Monitor /usr/lib/libmrpt-maps.so /usr/lib/libmrpt-slam.so /usr/lib/libmrpt-base.so /etc/init.d/robotManager; do
    printf 'FILE\t%s\n' "$f"
    ls -ld "$f" 2>&1
    ls -lidL "$f" 2>/dev/null || true
done
exit 0
'''

def remote(script, timeout=100):
    p = subprocess.run(SSH, input=script.encode(), stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=timeout)
    if p.returncode:
        raise RuntimeError('SSH exit %d: %s' % (p.returncode, p.stderr.decode(errors='replace')[:300]))
    return p.stdout

def metadata():
    s = remote(META).decode(errors='replace')
    if 'IDENT\t0\n' not in s or 'MAC\t64:90:c1:6c:81:08\n' not in s:
        raise RuntimeError('Nie potwierdzono tozsamosci robota')
    return s

def process_signature(s):
    sig = []
    for line in s.splitlines():
        if line.startswith(('BOOT\t', 'PROC\t')):
            sig.append(line)
        elif line.startswith('STAT\t'):
            p = line.split('\t', 2)
            fields = p[2].rsplit(') ', 1)[-1].split()
            if len(fields) >= 20:
                sig.append(p[1] + ' start_ticks=' + fields[19])
    return sorted(sig)

def candidates(s):
    out = {}
    for line in s.splitlines():
        if line.startswith('PROC\t'):
            _, name, p, _ = line.split('\t', 3)
            if name in NAMES and re.fullmatch(r'/proc/[1-9][0-9]*', p):
                out['running/' + name + '-' + p.rsplit('/',1)[1]] = p + '/exe'
        elif line.startswith('LIB\t'):
            p = line[4:]
            if re.fullmatch(r'/(?:usr/lib|lib|overlay/usr/lib|secret(?:/[^/\t ]+)*)/libmrpt-(?:maps|slam|base)\.so(?:\.[0-9.]+)?', p):
                out['mapped/' + p.lstrip('/')] = p
    for p in FILES:
        out['installed/' + p.lstrip('/')] = p
    return out

def main():
    before = metadata()
    records = []
    tmp = OUT.with_name(OUT.name + '.partial')
    os.umask(0o077)
    if tmp.exists():
        raise RuntimeError('Istnieje poprzedni plik .partial; sprawdz przed ponowieniem')
    with zipfile.ZipFile(tmp, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('metadata-before.txt', before)
        for label, p in candidates(before).items():
            print('Odczyt:', label, flush=True)
            row = {'source': p, 'member': label}
            try:
                quoted = shlex.quote(p)
                # The cap is deliberately independent of the old factory file sizes.
                n = int(remote('set -e\nwc -c < ' + quoted + '\n').strip())
                if not 0 < n <= MAX:
                    raise ValueError('Nieprawidlowy rozmiar: %d' % n)
                b = remote('set -e\ncat ' + quoted + '\n')
                if len(b) != n:
                    raise ValueError('Rozmiar zmienil sie podczas odczytu')
                row.update(size=len(b), sha256=hashlib.sha256(b).hexdigest())
                z.writestr(label, b)
            except (RuntimeError, ValueError, subprocess.SubprocessError) as e:
                row['error'] = str(e)
                print('  Niedostepny:', str(e), flush=True)
            records.append(row)
        after = metadata()
        stable = process_signature(before) == process_signature(after)
        z.writestr('metadata-after.txt', after)
        z.writestr('manifest.json', json.dumps({'captured_utc':datetime.now(timezone.utc).isoformat(),
                   'observed_process_identity_unchanged':stable, 'files':records,
                   'native_restore_verified':False}, indent=2))
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None:
            raise RuntimeError('Uszkodzone archiwum')
    os.replace(tmp, OUT)
    OUT.chmod(0o644)
    print('Procesy niezmienione podczas odczytu:', stable)
    print('Odczytane pliki:', sum('sha256' in x for x in records), '/', len(records))
    print('ARCHIWUM:', OUT)

if __name__ == '__main__':
    main()
