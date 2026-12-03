#!/usr/bin/env python3
"""Add the existing six-state HaierPi history to the heat-pump view."""
import argparse
import base64
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import tempfile

class WS:
    """Small RFC 6455 text-frame client; requires NO third-party Python modules."""
    def __init__(self, host, port, path):
        self.socket = socket.create_connection((host, port), timeout=18)
        self.socket.settimeout(25)
        self.buf = b""
        self.seq = 0
        key = base64.b64encode(os.urandom(16)).decode()
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Connection: Upgrade\r\nUpgrade: websocket\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.socket.sendall(request.encode("ascii"))
        response = b""
        while b"\r\n\r\n" not in response:
            data = self.socket.recv(4096)
            if not data:
                raise RuntimeError("WebSocket refused connection")
            response += data
            if len(response) > 16384:
                raise RuntimeError("WebSocket response headers too large")
        header, self.buf = response.split(b"\r\n\r\n", 1)
        status = header.split(b"\r\n", 1)[0]
        if b" 101 " not in status:
            raise RuntimeError("HA WebSocket upgrade refused: " + status.decode(errors="replace"))
        accept = base64.b64encode(hashlib.sha1((
            key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        if b"sec-websocket-accept: " + accept.lower() not in header.lower():
            raise RuntimeError("HA WebSocket handshake validation failed")

    def close(self):
        self.socket.close()

    def exact(self, n):
        while len(self.buf) < n:
            part = self.socket.recv(max(4096, n - len(self.buf)))
            if not part:
                raise RuntimeError("WebSocket connection closed unexpectedly")
            self.buf += part
        item, self.buf = self.buf[:n], self.buf[n:]
        return item

    def frame(self, op, data):
        mask = os.urandom(4)
        n = len(data)
        header = bytes([0x80 | op])
        if n < 126:
            header += bytes([0x80 | n])
        elif n < 65536:
            header += bytes([0x80 | 126]) + struct.pack("!H", n)
        else:
            header += bytes([0x80 | 127]) + struct.pack("!Q", n)
        masked = bytes(b ^ mask[i % 4] for i,b in enumerate(data))
        self.socket.sendall(header + mask + masked)

    def send(self, obj):
        self.frame(1, json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode("utf-8"))

    def recv(self):
        chunks=[]
        while True:
            a,b=self.exact(2)
            op=a & 0x0F
            is_final=bool(a & 0x80)
            masked=bool(b & 0x80)
            size=b & 0x7F
            if size==126: size=struct.unpack("!H",self.exact(2))[0]
            if size==127: size=struct.unpack("!Q",self.exact(8))[0]
            if size>4_000_000:
                raise RuntimeError("WebSocket message too large")
            mask=self.exact(4) if masked else None
            data=self.exact(size)
            if mask is not None:
                data=bytes(ch ^ mask[i%4] for i,ch in enumerate(data))
            if op==8:
                raise RuntimeError("Home Assistant closed WebSocket")
            if op==9:
                self.frame(10,data)
                continue
            if op==10:
                continue
            if op not in (0,1):
                continue
            chunks.append(data)
            if is_final:
                try:
                    return json.loads(b"".join(chunks).decode("utf-8"))
                except (ValueError,UnicodeDecodeError) as exc:
                    raise RuntimeError("Invalid HA WebSocket JSON") from exc

    def call(self, name, **kwargs):
        self.seq+=1
        id=self.seq
        self.send(dict(type=name,id=id,**kwargs))
        while True:
            answer=self.recv()
            if answer.get("type")=="result" and answer.get("id")==id:
                if not answer.get("success"):
                    raise RuntimeError(
                        f"{name} rejected: " + str(answer.get("error",{})))
                return answer["result"]

ENTITY = "sensor.haierpi_historia_trybow"
OPTIONS = {f"{p} {f} FLimit" for p in ("Eco", "Quiet", "Turbo") for f in ("bez", "z")}
PRESETS = {"select.haierpi_preset", "sensor.haier_preset_mode"}
FLIMIT = {"binary_sensor.haierpi_flimiton", "switch.haierpi_flimit_relay"}
CARD = {"type": "history-graph", "title": "Haier – historia trybów",
        "hours_to_show": 24, "entities": [ENTITY]}

def cards_in(obj):
    if isinstance(obj, dict):
        if obj.get("type") == "history-graph":
            yield obj
        for key in ("cards", "sections", "card"):
            yield from cards_in(obj.get(key))
    elif isinstance(obj, list):
        for item in obj:
            yield from cards_in(item)

def entity_ids(card):
    rows = card.get("entities", [])
    if not isinstance(rows, list):
        return []
    return [r if isinstance(r, str) else r.get("entity") if isinstance(r, dict) else None for r in rows]

def transform(config):
    if not isinstance(config, dict) or config.get("strategy") or not isinstance(config.get("views"), list):
        raise ValueError("Pulpit nie jest edytowalnym pulpitem Lovelace")
    out = copy.deepcopy(config)
    views = [v for v in out["views"] if isinstance(v, dict) and v.get("path") == "pompa-ciepla"]
    if len(views) != 1 or views[0].get("strategy"):
        raise ValueError("Nie znaleziono jednej zakładki pompa-ciepla")
    view = views[0]
    graphs = list(cards_in(view))
    if any(ENTITY in entity_ids(c) for c in graphs):
        return out
    old = [c for c in graphs if entity_ids(c)
           and set(entity_ids(c)) & PRESETS
           and set(entity_ids(c)) <= PRESETS | FLIMIT
           and all(isinstance(r, str) or (isinstance(r, dict) and set(r) <= {"entity", "name"})
                   for r in c["entities"])]
    if len(old) == 1:
        old[0].update(copy.deepcopy(CARD))
    elif view.get("type") == "sections" and isinstance(view.get("sections"), list):
        view["sections"].append({"type": "grid", "cards": [copy.deepcopy(CARD)]})
    elif isinstance(view.get("cards"), list) and view.get("type") != "panel" and not view.get("panel"):
        view["cards"].append(copy.deepcopy(CARD))
    else:
        raise ValueError("Nieobsługiwany układ zakładki; bez zmian")
    return out

def selftest():
    old = {"views": [{"path": "pompa-ciepla", "cards": [
        {"type": "history-graph", "entities": ["select.haierpi_preset", "binary_sensor.haierpi_flimiton"]},
        {"type": "entities", "entities": ["switch.test"]}]},
        {"path": "inne", "cards": [{"type": "markdown", "content": "test"}]}]}
    snapshot = copy.deepcopy(old)
    new = transform(old)
    assert old == snapshot and new["views"][1] == old["views"][1]
    assert new["views"][0]["cards"] == [CARD, old["views"][0]["cards"][1]]
    assert transform(new) == new
    sections = {"views": [{"path": "pompa-ciepla", "type": "sections", "sections": []}]}
    assert transform(sections)["views"][0]["sections"][0]["cards"] == [CARD]
    existing = {"views": [{"path": "pompa-ciepla", "cards": [CARD]}]}
    assert transform(existing) == existing
    for bad in ({"views": []}, {"views": [old["views"][0]] * 2}, {"views": [], "strategy": {"type": "test"}}):
        try:
            transform(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("Expected safe refusal")
    print("SELFTEST OK")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    selftest()
    if args.self_test:
        return
    root = Path("/config")
    if not (root / "configuration.yaml").is_file():
        raise RuntimeError("Uruchom w terminalu Home Assistanta")
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RuntimeError("Terminal nie ma uprawnień Supervisor API")
    client = WS("supervisor", 80, "/core/websocket")
    try:
        if client.recv().get("type") != "auth_required":
            raise RuntimeError("Nieoczekiwane uwierzytelnianie HA")
        client.send({"type": "auth", "access_token": token})
        if client.recv().get("type") != "auth_ok":
            raise RuntimeError("HA odrzucił uwierzytelnianie")
        state = next((s for s in client.call("get_states") if s.get("entity_id") == ENTITY), None)
        if not state or set(state.get("attributes", {}).get("options", [])) != OPTIONS:
            raise RuntimeError("Brak potwierdzonego sensora sześciu trybów")
        before = client.call("lovelace/config", force=True)
        after = transform(before)
        if before == after:
            print("Historia jest już na pulpicie. Bez zmian.")
            return
        if not args.apply:
            print("DRY RUN OK. Dodana lub zaktualizowana karta historii.")
            return
        backup_dir = root / "lovelace-backups"
        if backup_dir.is_symlink():
            raise RuntimeError("Nieprawidłowy katalog kopii")
        backup_dir.mkdir(mode=0o700, exist_ok=True)
        fd, filename = tempfile.mkstemp(prefix="haier-modes-", suffix=".json", dir=backup_dir)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(before, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        if client.call("lovelace/config", force=True) != before:
            raise RuntimeError("Pulpit zmieniony równolegle; przerwano")
        client.call("lovelace/config/save", config=after)
        if client.call("lovelace/config", force=True) != after:
            raise RuntimeError("Weryfikacja zapisu nieudana. Kopia: " + filename)
        print("OK: Pompa ciepła – historia 6 trybów, 24 h. Kopia:", filename)
        print("Odśwież przeglądarkę. Restart HA niepotrzebny.")
    finally:
        client.close()

if __name__ == "__main__":
    main()
