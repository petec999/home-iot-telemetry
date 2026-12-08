"""Read-only local map capability probe; never send set_* or upload commands."""
import re

PROPERTIES=("sw_info","hw_info","map_num","cur_mapid","remember_map","has_map","has_newmap")
METHODS=("get_map","get_downloadstatus","get_map_v1")

def safe_scalar(value):
    if type(value) in (int,float,bool) or value is None:
        return value
    if isinstance(value,str) and re.fullmatch(r"[a-zA-Z0-9._ -]{1,80}",value):
        # Firmware strings, map IDs, and short status labels only.
        if len(value)==32 and re.fullmatch(r"[0-9a-fA-F]+",value):
            return "<redacted>"
        return value
    return {"type":type(value).__name__}

def safe_result(value,depth=0):
    if depth>4:
        return {"type":type(value).__name__}
    if isinstance(value,(list,tuple)):
        return [safe_result(x,depth+1) for x in value[:32]]
    if isinstance(value,dict):
        # Do not echo URLs, tokens, credentials, names or arbitrary raw map data.
        allowed={"id","cur","map_id","mapID","mapid","status","state","code","result","maps","map_list","count"}
        out={k:safe_result(v,depth+1) for k,v in value.items() if k in allowed}
        out["_other_field_count"]=sum(k not in allowed for k in value)
        # VIOMI_CURPOS_SHAPE_DIAGNOSTIC_V1: read-only, no coordinate values returned.
    try:
        raw=device.send("get_curpos",[],retry_count=0)
        if isinstance(raw,(list,tuple)):
            out["position"]={"response_type":type(raw).__name__,
                "count":len(raw),"quartets":len(raw)//4,"remainder":len(raw)%4,
                "item_types":[type(v).__name__ for v in raw[:8]]}
        else:
            out["position"]={"response_type":type(raw).__name__}
    except Exception as err:
        out["position"]={"error_type":type(err).__name__}
    return out
    return safe_scalar(value)

def probe(device):
    out={"properties":{},"methods":{}}
    for key in PROPERTIES:
        try:
            raw=device.send("get_prop",[key],retry_count=1)
            out["properties"][key]=safe_result(raw)
        except Exception as err:
            out["properties"][key]={"error_type":type(err).__name__}
    for method in METHODS:
        try:
            out["methods"][method]=safe_result(device.send(method,[],retry_count=1))
        except Exception as err:
            out["methods"][method]={"error_type":type(err).__name__}
    # Some legacy implementations distinguish omitted params from an empty list.
    for method in ("get_map","get_map_v1"):
        try:
            out["methods"][method+"_no_params"]=safe_result(device.send(method,retry_count=1))
        except Exception as err:
            out["methods"][method+"_no_params"]={"error_type":type(err).__name__}
    return out
