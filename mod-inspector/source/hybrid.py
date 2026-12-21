"""One offline assessment for a browser File or a server-owned ZIP."""
import hashlib
import json
from pathlib import Path

from check_links import IANA_REGISTRY, check_reports
from coverage_gate import combine
from scan import Scan
from satisfactory import inspect_mod
from source_review import attach, read_library


ENGINE_FILES = ("switch_tables.py", "unreal_blocks.py", "scan.py", "check_links.py", "coverage_gate.py", "zip_guard.py","source_review.py",
                "release_delta.py", "hybrid.py", "satisfactory.py", "native_code.py", "definitions.py", "iana-special-use-domains.csv")
MAX_PACKAGE = 4 * 1024 ** 3
MAX_EVIDENCE = 120


def revision():
    state = hashlib.sha256()
    for name in ENGINE_FILES:
        state.update(name.encode() + b"\0")
        state.update(Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n"))
    return state.hexdigest()


def assess(source, feeds=(), audits=(), pool=None, library=None, environment=None):
    """Only the trusted operator can supply offline definitions and local audit records."""
    if source.stat().st_size > MAX_PACKAGE:
        raise ValueError("ZIP exceeds the 4 GiB intake limit")
    profiles, library_id = read_library(library or Path(__file__).with_name("references.json"))
    outer = Scan(source, pool).run()
    if pool:
        for match in pool.matches[:64]:
            outer["findings"].append({"rule":"DEFINITION_MATCH", "level":"review","path":match["path"],
                "why":"A local definition matched. Inspect the rule or hash before deciding.", "evidence":match})
        if pool.gaps:
            outer["coverage_gaps"].append({"rule":"DEFINITION_COVERAGE","path":"Package",
                "why":"The definition check has gaps.", "evidence":pool.gaps[:8]})
    mod = inspect_mod(outer)
    outer["findings"][:0] = mod["issues"]
    sources = [outer] + [a["archives"][0] for a in audits]
    native = []
    inspected_sources = []
    for report in sources:
        for member in report["members"]:
            for record in (member, *member.get("pak", {}).get("directory", []), *member.get("decoded_assets", [])):
                if "source_cues" in record:
                    inspected_sources.append({"path":record["path"],"calls":record["source_cues"]})
                if record.get("type") == "pe":
                    if "behavior" in record.get("native_code", {}):
                        info=attach(record["native_code"],record,mod["targets"],profiles,environment)
                        native.append({"path":record["path"],"source_map":info,**record["native_code"]})
                        if info.get("status")=="matched":
                            for gap in report["coverage_gaps"]:
                                if gap["rule"]=="NATIVE_FLOW" and gap["path"]==record["path"] and isinstance(gap.get("evidence"),dict):
                                    gap["evidence"].update(source_origins=info["checked"],symbol_origins=info["symbol_count"])
                                    gap["why"]="Indirect destinations remain unknown. Source lines and compiler symbols identify the callers only."
                        if info.get("review"):
                            outer["findings"].append({"rule":"REFERENCE_SOURCE","level":"review","path":record["path"],
                                "why":"Build source contains calls that warrant review.","evidence":info["review"][:8]})
                        if environment is not None and info["status"]!="matched":
                            outer["coverage_gaps"].append({"rule":"SOURCE_REFERENCE","path":record["path"],
                                "why":"Requested source coverage unavailable. "+info["status"]})
                    elif not any(g["path"] == record["path"] for g in report["coverage_gaps"]):
                        report["coverage_gaps"].append({"rule": "NATIVE_CODE", "path": record["path"],
                            "why": "Missing native instruction report. Regenerate the extraction audit."})
    links = check_reports(sources, feeds)
    result, = combine([outer], audits, links)
    # Keep the UI and worker handoff small even for very large inventories.
    alerts = result["review_findings"]
    gaps = result["coverage_gaps"]
    flagged = set(result["review_urls"])
    links.sort(key=lambda row: (row["url"] not in flagged, row["url"]))
    rows = []
    for row in links[:MAX_EVIDENCE]:
        # Do not include the storage path of a server's quarantine directory.
        locations = [{k: v for k, v in loc.items() if k != "archive"} for loc in row["locations"][:5]]
        rows.append({"url": row["url"], "signals": row["signals"],
                     "matches": row["reputation_matches"], "locations": locations,
                     "occurrences": len(row["locations"])})
    return {
        "schema": 1, "unreal":outer["unreal"], "engine_sha256": revision(), "sha256": outer["sha256"],
        "satisfactory": {"targets": mod["targets"], "issue_count": len(mod["issues"])},
        "native_code": native[:MAX_EVIDENCE],
        "malware_definitions": pool.report() if pool else None,
        "source_library_sha256":library_id, "source_files":len(inspected_sources),
        "source_examples":inspected_sources[:MAX_EVIDENCE],
        "name": source.name, "bytes": outer["bytes"], "status": result["status"],
        "decision": "continue" if result["status"] == "no_static_alerts" else "hold",
        "scope": result["scope"], "definitions": [meta for meta, _ in feeds],
        "registry_sha256": hashlib.sha256(IANA_REGISTRY.read_bytes()).hexdigest(),
        "counts": {"files": outer["member_count"], "hashed": outer["hashed_members"],
                   "details": outer["summary"], "findings": len(alerts),
                   "gaps": len(gaps), "links": len(links), "review_links": len(result["review_urls"]),
                   "containers_verified": len(result["verified_extractions"]), "dlls_decoded": len(native),
                   "instructions": sum(r["decoded_instructions"] for r in native)},
        "findings": alerts[:MAX_EVIDENCE], "gaps": gaps[:MAX_EVIDENCE], "links": rows,
        "evidence_limit": MAX_EVIDENCE,
    }


def encode(report):
    return json.dumps(report, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
