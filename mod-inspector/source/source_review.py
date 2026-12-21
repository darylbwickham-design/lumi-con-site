"""Static source cues and exact-build, data-only source maps."""
from collections import Counter
from native_code import transfer_signature
import hashlib
import json
from pathlib import Path
import re

CPP = {".cpp",".c",".cc",".cxx",".h",".hh",".hpp",".inl",".cs"}
CALL = re.compile(r"\b(CreateRequest|ProcessRequest|WinHttp\w+|URLDownloadTo\w+|InternetOpenUrl\w*|"
                  r"curl_easy_perform|CreateProc|CreateProcess[AW]?|ShellExecute(?:Ex)?[AW]?|WinExec|"
                  r"GetDllHandle|LoadLibrary(?:Ex)?[AW]?|GetDllExport|GetProcAddress|"
                  r"WriteProcessMemory|CreateRemoteThread(?:Ex)?|SaveArrayToFile|SaveStringToFile|"
                  r"SetTimer|RegisterCompiledInInfo)\s*\(")
# Preserve offsets. Source cues are intentionally lexical, not proof of control flow.
SKIP = re.compile(r'//[^\n]*|/\*.*?(?:\*/|\Z)|"(?:[^"\\]|\\.)*(?:"|\Z)',re.S)

def cues(text):
    masked=SKIP.sub(lambda m: "\n"*m[0].count("\n") or " ",text)
    result=[]
    pos=0
    line=1
    for match in CALL.finditer(masked):
        line+=masked.count("\n",pos,match.start())
        pos=match.start()
        name=match[1]
        category=("timer" if name=="SetTimer" else "registration" if name=="RegisterCompiledInInfo"
                  else "file write" if name.startswith("Save") else "lookup" if name in ("GetProcAddress","GetDllExport")
                  else "load" if name.startswith(("GetDllHandle","LoadLibrary"))
                  else "process" if name.startswith(("CreateProc","WinExec","ShellExecute"))
                  else "remote process" if name.startswith(("WriteProcess","CreateRemote"))
                  else "request")
        result.append({"line":line,"symbol":name,"category":category})
        if len(result)>4096:
            raise ValueError("source call evidence limit")
    return result

def review(rows):
    kinds={r["category"] for r in rows}
    return "remote process" in kinds or ("request" in kinds and bool({"load","process"} & kinds))

def identity(target):
    return {k:target[k] for k in ("reference","version","platform","game","dependencies","modules")}

def read_library(path):
    if path.stat().st_size>8*1024*1024:
        raise ValueError("source library exceeds 8 MiB")
    raw=path.read_bytes()
    doc=json.loads(raw)
    if doc.get("schema")!=1 or not isinstance(doc["profiles"],dict) or len(doc["profiles"])>1000:
        raise ValueError("unsupported source library")
    return doc["profiles"],hashlib.sha256(raw).hexdigest()

def attach(native, record, targets, profiles, environment=None):
    """Build symbols locate a call. They cannot select a live virtual implementation."""
    digest=record.get("sha256")
    ref=profiles.get(digest)
    if not ref:
        return {"status":"no exact binary"}
    matches=[t for t in targets if t["platform"]=="Single target" or record["path"].startswith(t["platform"]+"/")]
    if len(matches)!=1 or identity(matches[0])!=ref["target"] or record["path"]!=ref["path"]:
        return {"status":"package metadata changed"}
    if environment is not None and environment!=ref["build"]:
        return {"status":"build context changed"}
    flow = native.get("behavior", {})
    if not ref.get("include_jumps"):
        return {"status":"outdated map, rebuild with jump coverage"}
    sites = ref["sites"]
    signature = transfer_signature((int(ip, 16), s["transfer"]) for ip, s in sites.items())
    if (len(sites) != flow.get("unresolved_control_sites") or signature != flow.get("unresolved_signature") or
        sum(s["transfer"]=="call" for s in sites.values()) != native["unresolved_indirect_calls"]):
        return {"status":"decoder coverage changed"}
    def origin(ip):
        site = sites[ip]
        return {"rva":ip, "transfer":site["transfer"],
                "location":site.get("location") if site["checked"] else None,
                "symbol":site.get("symbol")}
    symbols = [origin(ip) for ip,site in sites.items() if site.get("symbol") and not site["checked"]]
    roots = [origin(row["rva"]) for row in flow.get("root_sites",[]) if row["rva"] in sites]
    counts=Counter()
    checked=fixed=located=0
    for ip,site in ref["sites"].items():
        if site.get("location"):
            located+=1
        if site["checked"]:
            checked+=1
            counts[site["location"].split(":")[0]]+=1
            fixed+=int(site["kind"]=="fixed")
    return {"status":"matched","sha256":digest, "build":ref["build"],
            "environment_checked":environment is not None,
            "root_origins":roots,"symbol_count":len(symbols),"symbol_sites":symbols[:16],
            "mapped_origins":checked+len(symbols),"jumps":sum(s["transfer"]=="jump" for s in sites.values()),
            "fixed":sum(s["kind"]=="fixed" for s in ref["sites"].values()),
            "fixed_checked":fixed, "located":located,"checked":checked,
            "top_files":dict(counts.most_common(8)), "source_cues":ref["source_cues"],
            "source_files_checked":ref["source_files_checked"],"review":ref["review"]}
