#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner-run native Home Assistant Markdown dashboard card installer.

One standalone stdlib script from a SHA-pinned GitHub commit. It uses only
Home Assistant's official websocket dashboard API. It does NOT run the blocked
custom JavaScript installer, edit JS files, manage Viomi maps, issue SSH/robot
commands, restart HA or publish synthetic MQTT observations.

Default: read-only discovery and preflight.
--apply: append one dedicated READ-ONLY view in the UNIQUE dashboard containing
         vacuum.viomi_v8_local, with a local backup and verify-after-save.
--rollback <BACKUP_FILENAME>: restore exactly if the deployed config still
                            matches this tool's saved post-change digest.
--dashboard <URL_PATH> [--view <view_path_or_title>]: explicit selection if
the automatic discovery finds more than one matching dashboard or view.

Requires Advanced SSH & Web Terminal (SUPERVISOR_TOKEN) or HA_TOKEN in the
operator's shell. Do not paste the token into chat or put it in the command.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import sys
import time
from urllib.parse import quote

CARD=json.loads("{\"type\":\"markdown\",\"title\":\"Viomi — archiwalny status mapy\",\"entity_id\":[\"sensor.viomi_archiwalny_kandydat_mapy\",\"input_text.viomi_floor_status\",\"vacuum.viomi_v8_local\"],\"content\":\"{% set sensor = 'sensor.viomi_archiwalny_kandydat_mapy' %}\\n{% set state = states(sensor) %}\\n{% set at = state_attr(sensor, 'observed_at_epoch') %}\\n{% set candidate = state_attr(sensor, 'archive_content_candidate') %}\\n{% set comparisons = state_attr(sensor, 'archived_floor_comparisons') %}\\n{% set comparisons = comparisons if comparisons is sequence and comparisons is not string else [] %}\\n{% set hits = comparisons | selectattr('archive_content_candidate', 'eq', true) | list %}\\n{% set full_matches = comparisons\\n   | selectattr('same_map_id', 'eq', true)\\n   | selectattr('same_map_catalogue', 'eq', true)\\n   | selectattr('same_static_scheme_grid', 'eq', true)\\n   | selectattr('stable_scheme_sections_qualified', 'eq', true) | list %}\\n{% set floor_labels = comparisons | map(attribute='floor') | list | sort %}\\n{% set match = hits[0] if hits | length == 1 else {} %}\\n{% set checkpoint = state_attr(sensor, 'live_checkpoint') %}\\n{% set checkpoint = checkpoint if checkpoint is mapping else {} %}\\n{% set count = checkpoint.get('scheme_vs_finished_changed_cells') %}\\n{% set raw = states('input_text.viomi_floor_status') %}\\n{% set fc = raw | from_json({}) %}\\n{% set age = as_timestamp(now()) - at if at is number else 1000000 %}\\n{% set valid =\\n  state == 'obserwacja'\\n  and candidate in ['parter', 'pietro']\\n  and at is number and age >= 0 and age < 180\\n  and state_attr(sensor, 'type') == 'ARCHIVE_OBSERVATION_ONLY'\\n  and state_attr(sensor, 'format') == 'viomi-floor-archive-observation-v1'\\n  and state_attr(sensor, 'outcome') == 'completed'\\n  and state_attr(sensor, 'two_consistent_ssh_reads') is sameas true\\n  and state_attr(sensor, 'verified_archive_count') == 2\\n  and state_attr(sensor, 'navigation_authorized') is sameas false\\n  and state_attr(sensor, 'restore_authorized') is sameas false\\n  and state_attr(sensor, 'room_cleaning_authorized') is sameas false\\n  and state_attr(sensor, 'physical_floor_confirmed') is sameas false\\n  and state_attr(sensor, 'active_floor_confirmation') is sameas false\\n  and state_attr(sensor, 'private_raw_data_in_output') is sameas false\\n  and state_attr(sensor, 'robot_commands') == 0\\n  and state_attr(sensor, 'robot_file_writes') == 0\\n  and state_attr(sensor, 'ha_config_writes') == 0\\n  and comparisons | length == 2 and hits | length == 1\\n  and floor_labels == ['parter', 'pietro']\\n  and full_matches | length == 1\\n  and full_matches[0].get('floor') == candidate\\n  and match.get('floor') == candidate\\n  and match.get('same_map_id') is sameas true\\n  and match.get('same_map_catalogue') is sameas true\\n  and match.get('same_static_scheme_grid') is sameas true\\n  and match.get('stable_scheme_sections_qualified') is sameas true\\n  and checkpoint.get('checkpoint_qualified_for_navigation') is sameas false\\n  and count is number and count >= 0 and count <= 2000000\\n  and fc is mapping and fc.get('a') == '' and fc.get('r') == 1\\n  and fc.get('b') == 0 and fc.get('p') == 0\\n  and is_state('vacuum.viomi_v8_local', 'docked')\\n%}\\n{% if valid %}\\n**Archiwalny kandydat: {{ 'parter' if candidate == 'parter' else 'piętro' }}**\\n\\nBieżąca mapa nadal wymaga przeglądu.\\nRóżnice siatki SLAM: **{{ '{:,}'.format(count) | replace(',', ' ') }} komórek**.\\n\\n*To nie jest potwierdzenie aktywnego piętra. Sprzątanie pokoi, stref i przywracanie map pozostają zablokowane.*\\n{% else %}\\n**Mapa niezatwierdzona**\\n\\nBrak świeżego, jednoznacznego odczytu archiwalnego albo mapa jest w trakcie weryfikacji. Nie można na tej podstawie sterować pokojami ani przywracać map.\\n{% endif %}\\n\"}")
CARD_ID="viomi-archiwum"
TITLE="Viomi — archiwum"
ICON="mdi:layers-triple"
VACUUM="vacuum.viomi_v8_local"
BACKUP_DIR=Path("/config/viomi-map-manager/markdown-dashboard-backups")
BACKUP_FORMAT="viomi-native-markdown-dashboard-backup-v1"
BACKUP_NAME=re.compile(r"viomi-markdown-[0-9]{10,18}-[a-f0-9]{12}\.json\Z")
MAX_MESSAGE=5*1024*1024

def require(cond, message):
    if not cond:
        raise ValueError(message)

def canonical(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,
                      separators=(",",":"),allow_nan=False).encode("utf-8")

def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()

class RemoteError(Exception):
    def __init__(self,code="remote_error"):
        self.code=str(code)[:65]
        super().__init__(self.code)

class HASocket:
    """Small RFC 6455 JSON-text client, standard library only."""
    def __init__(self,host,port,token,path):
        self.host=host
        self.port=port
        self.token=token
        self.path=path
        self.sock=None
        self.reader=None
        self.next_id=0

    def __enter__(self):
        try:
            self.sock=socket.create_connection((self.host,self.port),timeout=12)
            self.sock.settimeout(25)
            key=__import__("base64").b64encode(os.urandom(16)).decode("ascii")
            request=("\r\n".join([
                "GET "+self.path+" HTTP/1.1",
                "Host: "+self.host+":"+str(self.port),
                "Upgrade: websocket",
                "Connection: Upgrade",
                "Sec-WebSocket-Key: "+key,
                "Sec-WebSocket-Version: 13",
                "Origin: http://"+self.host+":"+str(self.port),
                "","",
            ])).encode("ascii")
            self.sock.sendall(request)
            self.reader=self.sock.makefile("rb")
            line=self.reader.readline(512)
            require(line.startswith(b"HTTP/1.1 101 ") or line.startswith(b"HTTP/1.0 101 "),
                    "Home Assistant WebSocket upgrade rejected")
            headers={}
            size=0
            while True:
                line=self.reader.readline(8192)
                size+=len(line)
                require(len(line)>0 and size<=16000,"Unexpected WebSocket handshake")
                if line in (b"\r\n",b"\n"):
                    break
                key_name,sep,value=line.partition(b":")
                require(bool(sep),"Invalid WebSocket header")
                headers[key_name.decode("ascii").strip().lower()]=value.decode(
                    "ascii").strip().lower()
            expected=__import__("base64").b64encode(hashlib.sha1(
                (key+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
            ).decode().lower()
            require(headers.get("sec-websocket-accept")==expected and
                    headers.get("upgrade")=="websocket",
                    "WebSocket endpoint verification failed")
            require(self._recv().get("type")=="auth_required","Unexpected HA auth handshake")
            self._send({"type":"auth","access_token":self.token})
            require(self._recv().get("type")=="auth_ok",
                    "HA WebSocket authentication refused")
            return self
        except BaseException:
            self.close()
            raise

    def _read(self,n):
        require(0<=n<=MAX_MESSAGE,"Unbounded HA response")
        data=self.reader.read(n)
        require(len(data)==n,"Truncated HA WebSocket frame")
        return data

    def _frame(self,opcode,payload):
        require(len(payload)<=MAX_MESSAGE,"Outbound message too large")
        mask=os.urandom(4)
        head=bytes([0x80|opcode])
        n=len(payload)
        if n<126:head+=bytes([0x80|n])
        elif n<65536:head+=b"\xfe"+struct.pack("!H",n)
        else:head+=b"\xff"+struct.pack("!Q",n)
        self.sock.sendall(head+mask+bytes(
            x^mask[i&3] for i,x in enumerate(payload)))

    def _send(self,obj):
        self._frame(1,canonical(obj))

    def _recv(self):
        chunks=[]
        active=False
        for _ in range(64):
            header=self._read(2)
            fin=bool(header[0]&0x80)
            opcode=header[0]&15
            require(not (header[0]&0x70),"Unsupported WebSocket frame extensions")
            n=header[1]&127
            require((header[1]&0x80)==0,"Masked server frame rejected")
            if n==126:n=struct.unpack("!H",self._read(2))[0]
            elif n==127:n=struct.unpack("!Q",self._read(8))[0]
            require(n<=MAX_MESSAGE and sum(len(x) for x in chunks)+n<=MAX_MESSAGE,
                    "Oversized dashboard response")
            payload=self._read(n)
            if opcode==9:
                self._frame(10,payload)
                continue
            if opcode==10:continue
            if opcode==8:raise RemoteError("websocket_closed")
            require(opcode==1 or (opcode==0 and active),
                    "Unexpected WebSocket message type")
            if opcode==1:require(not active,"Overlapping WebSocket messages")
            chunks.append(payload)
            if fin:
                obj=json.loads(b"".join(chunks).decode("utf-8"))
                require(type(obj) is dict,"Non-object HA response")
                return obj
            active=True
        raise RemoteError("websocket_response_limit")

    def call(self,kind,**args):
        self.next_id+=1
        identifier=self.next_id
        self._send({"id":identifier,"type":kind,**args})
        for _ in range(64):
            answer=self._recv()
            if answer.get("id")!=identifier:continue
            if answer.get("type")=="result":
                if answer.get("success") is True:return answer.get("result")
                error=answer.get("error")
                raise RemoteError(error.get("code","api_error") if type(error) is dict
                                  else "api_error")
            raise RemoteError("unexpected_message_type")
        raise RemoteError("response_sequence_limit")

    def close(self):
        try:
            if self.reader is not None:self.reader.close()
        finally:
            if self.sock is not None:self.sock.close()
            self.reader=None
            self.sock=None

    def __exit__(self,exc_type,exc,tb):
        self.close()


def dashboard_paths(ws):
    """Bounded discovery, safely falling back to default/explicit URL."""
    paths={None}
    skipped=set()
    for kind in ("lovelace/dashboards/list","get_panels"):
        try:items=ws.call(kind)
        except RemoteError:continue
        if kind=="lovelace/dashboards/list":
            if type(items) is list:
                for item in items[:48]:
                    if type(item) is not dict:continue
                    path=item.get("url_path")
                    if type(path) is not str or len(path)>90:continue
                    if item.get("mode")=="yaml":
                        skipped.add(path)
                    else:paths.add(path)
        elif type(items) is dict:
            for path,item in list(items.items())[:48]:
                if type(item) is not dict or item.get("component_name")!="lovelace":
                    continue
                panel=item.get("config") or {}
                if type(panel) is dict and panel.get("mode")=="yaml":
                    skipped.add(path)
                elif type(path) is str and 0<len(path)<=90:
                    paths.add(path)
    paths.update(("lovelace",))
    return sorted((p for p in paths if p not in skipped),
                  key=lambda p:("" if p is None else p))


def references_vacuum(obj,depth=0):
    """Match actual entity-config property, not merely a markdown string."""
    if depth>20:return False
    if type(obj) is dict:
        if obj.get("entity")==VACUUM:
            return True
        return any(references_vacuum(v,depth+1) for v in obj.values()
                   if type(v) in (dict,list))
    if type(obj) is list:
        return any(references_vacuum(x,depth+1) for x in obj[:200])
    return False


def target(ws,path=None,view=None):
    if path=="default":path=None
    explicit=path is not None
    paths=[path] if explicit else dashboard_paths(ws)
    matches=[]
    for p in paths[:48]:
        try:config=ws.call("lovelace/config",url_path=p)
        except RemoteError:continue
        if type(config) is not dict or type(config.get("views")) is not list:
            continue
        if "strategy" in config:continue
        for i,v in enumerate(config["views"]):
            if type(v) is not dict:continue
            if view is not None and v.get("path")!=view and v.get("title")!=view:
                continue
            if references_vacuum(v):
                matches.append((p,i,config))
    # Since HA 2026 may resolve the default url_path=None to the named
    # "lovelace" storage dashboard, those two paths can be aliases.
    # Collapse ONLY byte-identical aliases; never collapse separate dashboards.
    if not explicit:
        matches=[item for item in matches
                 if not (item[0] is None and
                         any(other[0]=="lovelace" and other[1]==item[1]
                             and other[2]==item[2] for other in matches))]
    require(len(matches)==1,
            "Expected exactly one dashboard/view with "+VACUUM+
            "; use --dashboard and optionally --view to choose explicitly")
    return matches[0]


def new_view():
    return {"title":TITLE,"path":CARD_ID,"icon":ICON,"cards":[copy.deepcopy(CARD)]}


def planned(config):
    """Append a NEW dashboard tab; never mutate the original map view."""
    require(type(config) is dict and type(config.get("views")) is list,
            "Dashboard does not have editable views")
    require("strategy" not in config,
            "Strategy-managed dashboard is not editable by this tool")
    views=config["views"]
    require(0<len(views)<=80,"Unexpected dashboard view count")
    desired=new_view()
    existing=[v for v in views if type(v) is dict and
              (v.get("path")==CARD_ID or v.get("title")==TITLE)]
    if existing:
        require(len(existing)==1 and existing[0]==desired,
                "Archive tab name/path is already occupied by another view")
        return copy.deepcopy(config),False
    after=copy.deepcopy(config)
    after["views"].append(desired)
    return after,True


def safe_backup_dir():
    parent=BACKUP_DIR.parent
    require(parent.is_dir() and not parent.is_symlink(),
            "Invalid private project directory")
    if not BACKUP_DIR.exists():
        BACKUP_DIR.mkdir(mode=0o700)
    require(BACKUP_DIR.is_dir() and not BACKUP_DIR.is_symlink(),
            "Backup directory is not a trusted directory")
    os.chmod(BACKUP_DIR,0o700)
    return BACKUP_DIR


def save_backup(data):
    directory=safe_backup_dir()
    name="viomi-markdown-"+str(int(time.time()))+"-"+secrets.token_hex(6)+".json"
    path=directory/name
    raw=canonical(data)
    require(len(raw)<=MAX_MESSAGE,"Dashboard backup is too large")
    flags=os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,"O_NOFOLLOW",0)
    fd=os.open(path,flags,0o600)
    with os.fdopen(fd,"wb") as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    handle=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(handle)
    finally:os.close(handle)
    return path


def save(ws,path,config):
    return ws.call("lovelace/config/save",url_path=path,config=config)


def install(ws,choice=None,view=None,apply=False):
    p,i,before=target(ws,choice,view)
    after,changed=planned(before)
    info={"dashboard":p if p is not None else "default",
          "detected_view_title":str(before["views"][i].get("title",""))[:90],
          "new_tab_path":CARD_ID,
          "action":"would_add" if changed else "already_installed",
          "changes_to_viomi_robot":False,"changes_to_floor_control":False}
    if not changed:
        return {**info,"result":"already_installed"}
    if not apply:
        return {**info,"result":"dry_run","dashboard_change_applied":False}
    # Re-read directly before save; fail closed if anyone edited the dashboard.
    require(ws.call("lovelace/config",url_path=p)==before,
            "Dashboard changed since inspection; refusing to overwrite")
    backup=save_backup({
        "format":BACKUP_FORMAT,"dashboard":p,"before":before,
        "before_sha256":digest(before),"after_sha256":digest(after),
        "tab_path":CARD_ID})
    try:
        save(ws,p,after)
        current=ws.call("lovelace/config",url_path=p)
        require(current==after,"Dashboard changed unexpectedly after save")
    except BaseException:
        # Never roll back over someone else's concurrent dashboard edits.
        try:
            current=ws.call("lovelace/config",url_path=p)
            if current==after:
                save(ws,p,before)
        except BaseException:
            pass
        raise
    return {**info,"result":"installed","dashboard_change_applied":True,
            "backup_filename":backup.name,
            "original_dashboard_unchanged_except_new_tab":True}


def rollback(ws,name):
    require(type(name) is str and BACKUP_NAME.fullmatch(name) is not None,
            "Invalid backup filename")
    require(BACKUP_DIR.is_dir() and not BACKUP_DIR.is_symlink(),
            "Backup directory is missing")
    path=BACKUP_DIR/name
    require(path.is_file() and not path.is_symlink() and
            path.stat().st_nlink==1 and 0<path.stat().st_size<=MAX_MESSAGE,
            "Unexpected or unsafe backup file")
    data=json.loads(path.read_bytes())
    require(type(data) is dict and data.get("format")==BACKUP_FORMAT and
            data.get("tab_path")==CARD_ID and
            type(data.get("before")) is dict and
            data.get("before_sha256")==digest(data["before"]),
            "Backup contents did not pass validation")
    p=data.get("dashboard")
    require(p is None or (type(p) is str and len(p)<=90),
            "Invalid dashboard identifier in backup")
    present=ws.call("lovelace/config",url_path=p)
    require(digest(present)==data.get("after_sha256"),
            "Dashboard changed since install; rollback would overwrite changes")
    expected,_=planned(data["before"])
    require(present==expected,"Backup does not match exactly one added view")
    save(ws,p,data["before"])
    restored=ws.call("lovelace/config",url_path=p)
    require(restored==data["before"],"Rollback verification failed")
    return {"result":"rolled_back","backup_filename":name,
            "dashboard":p if p is not None else "default",
            "robot_commands":0,"floor_control_unchanged":True}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--apply",action="store_true",help="Add one archive tab to the unique Viomi dashboard")
    modes.add_argument("--rollback",metavar="BACKUP_NAME",help="Undo only if dashboard has not changed since install")
    parser.add_argument("--dashboard",metavar="URL_PATH",
                        help="Dashboard URL path, or 'default'; otherwise auto-detect by Viomi entity")
    parser.add_argument("--view",metavar="VIEW_PATH_OR_TITLE",
                        help="Disambiguate the existing view containing Viomi")
    args=parser.parse_args()
    require(not (args.rollback and (args.dashboard or args.view)),
            "Rollback reads target dashboard from the original backup")
    token=os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")
    require(type(token) is str and bool(token),
            "HA token missing in SSH add-on; do not paste it in the command")
    host,port,path=("supervisor",80,"/core/websocket") if os.environ.get(
        "SUPERVISOR_TOKEN") else ("homeassistant",8123,"/api/websocket")
    with HASocket(host,port,token,path) as ws:
        report=(rollback(ws,args.rollback) if args.rollback else
                install(ws,args.dashboard,args.view,args.apply))
    print(json.dumps(report,ensure_ascii=False,sort_keys=True))
    return 0


if __name__=="__main__":
    try:sys.exit(main())
    except (ValueError,RemoteError,OSError,TimeoutError,KeyError,TypeError) as err:
        # Never echo auth token, raw dashboard data or map geometry.
        if isinstance(err,RemoteError):
            why="HA websocket request denied ("+err.code+")"
        elif isinstance(err,ValueError):
            why=str(err)[:180]
        else:
            why="System error ("+type(err).__name__+")"
        sys.stderr.write("ERROR: "+why+"\n")
        sys.exit(2)
