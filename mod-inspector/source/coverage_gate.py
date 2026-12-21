"""Combine locally generated scanner reports. Never trust reports from uploaders."""
from collections import defaultdict
from pathlib import PurePosixPath
import re


def digest(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def inventory_ok(report):
    rows = report["members"]
    return (len(rows) == report["hashed_members"] == report["member_count"]
            and all(digest(row.get("sha256")) for row in rows)
            and len({row["path"].casefold() for row in rows}) == len(rows))


def reconcile(container, result, files):
    """Require every indexed filename and byte count, including both halves of split assets."""
    if (result["status"] != "extracted" or result.get("extract_exit") != 0
            or result.get("reported_errors") != 0 or result["files_examined"] != len(files)):
        return False
    pending = dict(files)
    if "pak" in container:
        index = container["pak"]
        entries = index.get("directory", [])
        if index["encrypted_index"] or len(entries) != index.get("index_entries"):
            return False
        for entry in entries:
            name = entry.get("archive_name", entry["path"]).lstrip("/")
            if entry.get("encrypted", True) or name not in pending:
                return False
            if pending.pop(name) != entry.get("uncompressed_bytes"):
                return False
    elif "iostore" in container:
        index = container["iostore"]
        entries = container.get("iostore_directory", [])
        headers = index.get("unlisted_chunk_types")
        if index["encrypted"] or headers not in ({}, {"6": 1}):
            return False
        if len({row["chunk"] for row in entries}) != len(entries) or len(entries) + len(headers) != index["chunks"]:
            return False
        mount = index["mount"]
        if mount.startswith("../../../"):
            mount = mount[9:]
        for entry in entries:
            name = mount + entry["path"]
            if name in pending:
                size = pending.pop(name)
            elif name.endswith((".uasset", ".umap")):
                root = name.rsplit(".", 1)[0]
                if root + ".uheader" not in pending or root + ".uexp" not in pending:
                    return False
                size = pending.pop(root + ".uheader") + pending.pop(root + ".uexp")
            else:
                return False
            if size != entry.get("bytes"):
                return False
    else:
        return False
    return not pending and len(entries) == result.get("reported_count")


def check_extraction(outer, audit):
    inner, = audit["archives"]
    if outer["sha256"] != inner["sha256"] or not digest(inner.get("extracted_bundle_sha256")):
        raise ValueError("Unreal report does not identify this ZIP and its extracted bundle")
    containers = {m["path"]: m for m in outer["members"] if m.get("type") in {"unreal pak", "unreal toc"}}
    groups = defaultdict(dict)
    for m in inner["members"]:
        if "!/" not in m["path"] and "!embedded/" not in m["path"]:
            key, _, name = m["path"].partition("/")
            groups[key][name] = m["bytes"]
    covered = set()
    verified = []
    gaps = list(inner["coverage_gaps"])
    seen = set()
    for row in audit["extraction"]:
        path = row["container"]
        name = PurePosixPath(path).name
        if path not in containers or name in seen:
            raise ValueError("Unknown or ambiguous container in extraction report")
        seen.add(name)
        files = groups.pop(name, {})
        container = containers[path]
        if not reconcile(container, row, files):
            gaps.append({"rule": "EXTRACTION_MISMATCH", "path": path,
                         "why": "Could not reconcile extractor status, indexed names, sizes and output files."})
            continue
        verified.append({"container": path, "indexed": row["reported_count"], "files": len(files)})
        if "pak" in container:
            covered.add(("PAK_CONTENT", path))
        else:
            for n in range(container["iostore"]["partitions"]):
                part = path[:-5] + (f"_s{n}" if n else "") + ".ucas"
                covered.add(("IOSTORE_PAYLOAD", part))
    if groups or not inventory_ok(inner) or not verified:
        gaps.append({"rule": "EXTRACTION_INVENTORY", "path": outer["file"],
                     "why": "Unmatched, incomplete, or empty extraction inventory."})
        covered.clear()
    return covered, verified, gaps


def combine(reports, audits, inspected):
    if not reports:
        raise ValueError("empty ZIP report")
    by_hash = {}
    for audit in audits:
        inner, = audit["archives"]
        sha = inner["sha256"]
        if sha in by_hash or sha not in {r["sha256"] for r in reports}:
            raise ValueError("duplicate Unreal audit or unmatched ZIP hash")
        by_hash[sha] = audit
    flagged = defaultdict(set)
    for row in inspected:
        if any(s["level"] == "review" for s in row["signals"]):
            for loc in row["locations"]:
                flagged[loc["archive_sha256"]].add(row["url"])
    results = []
    for report in reports:
        sha = report["sha256"]
        if not digest(sha):
            raise ValueError("invalid package hash")
        covered, verified, gaps = set(), [], []
        findings = list(report["findings"])
        if "extracted_bundle_sha256" in report:
            gaps.append({"rule": "OUTER_REPORT_MISSING", "path": report["file"],
                         "why": "An asset-only scan does not include the original ZIP."})
        if not report["members"] or not inventory_ok(report):
            gaps.append({"rule": "ZIP_INVENTORY", "path": report["file"],
                         "why": "Empty, duplicate or incomplete member inventory."})
        if sha in by_hash:
            covered, verified, extra = check_extraction(report, by_hash[sha])
            gaps.extend(extra)
            findings.extend(by_hash[sha]["archives"][0]["findings"])
        gaps.extend(g for g in report["coverage_gaps"] if (g["rule"], g["path"]) not in covered)
        reviews = [f for f in findings if f["level"] == "review"]
        status = "review" if reviews or flagged[sha] else "incomplete" if gaps else "no_static_alerts"
        results.append({"file": report["file"], "sha256": sha, "status": status,
                        "verified_extractions": verified, "coverage_gaps": gaps,
                        "review_findings": reviews, "review_urls": sorted(flagged[sha]),
                        "scope": "Static checks include supported x64 calls. Runtime behavior, indirect targets and Blueprint logic are not fully determined."})
    return results
