#!/usr/bin/env python3
"""Pinned individual migrations for an existing HA; not a full system restore."""
import argparse, hashlib, json, os, subprocess, sys, tempfile, urllib.request
from pathlib import Path
M=json.loads("{\"version\":\"2026.12.05-1\",\"source_commit\":\"81765729e4ecc54753537671570fd2e2f7f40e5e\",\"classification\":\"development-checkpoint\",\"recipes\":{\"viomi-error-codes\":{\"path\":\"home_assistant/viomi/install-error-code-fix.py\",\"status\":\"Odczyt stanu po wdrożeniu potwierdzony; restart Core dla nowego dekodera.\",\"check\":[],\"blob\":\"6f3e55b152fdd293f1e2bfac13d3d98bd5897db7\",\"apply\":[\"--apply\"]},\"viomi-position\":{\"path\":\"home_assistant/viomi/install-direct-position-15s.py\",\"status\":\"Kandydat; częstotliwość i zgodność geometrii do sprawdzenia.\",\"check\":[\"--self-test\"],\"blob\":\"d273ef3aee3b0ba556ecdcff715cbd3bc51efea9\",\"apply\":[\"--apply\"]},\"viomi-floor-bridge\":{\"path\":\"home_assistant/viomi/install-native-floor-bridge.py\",\"status\":\"Mostek działa; różne mapy i zgodność obrazu NIEpotwierdzone. Nie uruchamiać podczas sprzątania.\",\"check\":[\"--self-test\"],\"blob\":\"d6ca421189c98d4c3bd1ae0bcd0ddc85cec32430\",\"apply\":[\"--apply\"]},\"viomi-rooms\":{\"path\":\"home_assistant/viomi/install-viomi-areas-0.1.14.py\",\"status\":\"Migracja 0.1.13/0.1.14; wdrożenie niepotwierdzone; poprawna mapa jest warunkiem sterowania.\",\"check\":[\"--self-test\"],\"blob\":\"dc7f79918d3be258fa4c542fc130ab09f736b87d\",\"apply\":[\"--apply\"]},\"pv-tiles\":{\"path\":\"home_assistant/pv/fix-overview-pv-tiles.py\",\"status\":\"Kafelki 0 W i 2,9 kWh potwierdzone 05.12; bez zmiany historii energii.\",\"check\":[\"--self-test\"],\"blob\":\"ee2c7aad5466dbcb97f78634f0a29d6607451d30\",\"apply\":[\"--apply\"]},\"pv-maintenance\":{\"path\":\"home_assistant/pv/finish-pv-maintenance.py\",\"status\":\"Migracja istniejącego PV; nie uruchamiać automatycznie po pv-tiles.\",\"check\":[\"--self-test\"],\"blob\":\"893edafda8d8b558856e88fadabf36f7cedd22ff\",\"apply\":[\"--apply\"]},\"haier-adaptive-audit\":{\"path\":\"home_assistant/install-haier-adaptive-audit.py\",\"status\":\"Karta diagnostyczna HA, nie aktualizacja oprogramowania NanoPi.\",\"check\":[\"--self-test\"],\"blob\":\"d63fc4f002d44d040fa89f3aa13f227ccc0e66d0\",\"apply\":[\"--apply\"]}}}")
RECIPES=M["recipes"]
RAW="https://raw.githubusercontent.com/petec999/home-iot-telemetry/"
def blob(data):
    return hashlib.sha1(("blob %d\0"%len(data)).encode()+data).hexdigest()
def verify(data, expected):
    if blob(data)!=expected: raise RuntimeError("Niezgodny hash pliku")
    compile(data,"<checkpoint>","exec")
    return data
def stage(root,k):
    r=RECIPES[k];root.mkdir(parents=True,exist_ok=True)
    target=root/(k+".py")
    if target.is_symlink():raise RuntimeError("Niedozwolony symlink")
    if target.is_file():
        verify(target.read_bytes(),r["blob"]);return target
    url=RAW+M["source_commit"]+"/"+r["path"]
    with urllib.request.urlopen(url,timeout=40) as f:data=f.read(2000001)
    if len(data)>2000000:raise RuntimeError("Nieoczekiwany rozmiar")
    verify(data,r["blob"])
    fd,p=tempfile.mkstemp(prefix=".checkpoint-",dir=root)
    try:
        with os.fdopen(fd,"wb") as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.link(p,target)
    finally:os.unlink(p)
    return target
def test():
    assert blob(b"test content\n")=="d670460b4b4aece5915caf5c68d12f560a9fe3e4"
    a=b"print(1)\n";assert verify(a,blob(a))==a
    try:verify(a+b"#",blob(a))
    except RuntimeError:pass
    else:raise AssertionError("Tampered data accepted")
    assert all(r["path"].startswith("home_assistant/") and len(r["blob"])==40 for r in RECIPES.values())
    print("PASS: checkpoint integrity self-test")
def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group()
    g.add_argument("--list",action="store_true");g.add_argument("--self-test",action="store_true")
    g.add_argument("--stage",choices=["all",*RECIPES]);g.add_argument("--check",choices=RECIPES);g.add_argument("--apply",choices=RECIPES)
    p.add_argument("--dir",type=Path,default=Path("/config/iot-checkpoints")/M["version"]);a=p.parse_args()
    if a.self_test:test();return
    if not(a.stage or a.check or a.apply):
        print("Checkpoint",M["version"],M["source_commit"],"\n",M["classification"])
        for k,r in RECIPES.items():print(k,"-",r["status"])
        return
    if a.apply:
        if not Path("/config/configuration.yaml").is_file():raise RuntimeError("Uruchom w terminalu HA")
        if (Path("/config/viomi-map-manager/floor-control/pending.json")).exists() and a.apply.startswith("viomi-"):raise RuntimeError("Przerwana operacja map; odzyskaj ja przed instalacja")
        print("UWAGA:",RECIPES[a.apply]["status"],flush=True)
    k=a.stage or a.check or a.apply
    for key in (RECIPES if k=="all" else [k]):
        f=stage(a.dir,key);print("OK SHA:",key,f,flush=True)
        if a.check or a.apply:subprocess.run([sys.executable,str(f),*RECIPES[key]["apply" if a.apply else "check"]],check=True)
if __name__=="__main__":
    try:main()
    except Exception as e:raise SystemExit("ERROR: "+str(e)) from None
