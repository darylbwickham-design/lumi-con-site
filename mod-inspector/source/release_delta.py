"""Compare two read-only ZIP scans without mistaking relocated evidence for new evidence."""
from collections import Counter, defaultdict


def unique_members(report):
    groups = defaultdict(list)
    for member in report["members"]:
        groups[member["path"].replace("\\", "/").casefold()].append(member)
    return {path: rows[0] for path, rows in groups.items() if len(rows) == 1}, sorted(
        path for path, rows in groups.items() if len(rows) > 1
    )


def import_map(member):
    return {
        (row["module"].casefold(), row["symbol"], row["delay_load"]): row
        for row in member.get("imports", [])
    }


def import_table_observed(member):
    return any("PE import and delay-import tables" in text for text in member.get("coverage", []))


def container_names(member):
    return {
        "pak": {entry["path"].split("!/", 1)[-1].lstrip("/") for entry in member.get("pak", {}).get("directory", [])},
        "iostore": {entry["path"] for entry in member.get("iostore_directory", [])},
    }


def describe_change(old, new):
    member = new or old
    result = {
        "path": member["path"], "type": member.get("type", "unknown"),
        "old_sha256": old.get("sha256") if old else None,
        "new_sha256": new.get("sha256") if new else None,
    }
    if not old:
        status = "added"
    elif not new:
        status = "removed"
    elif not (result["old_sha256"] and result["new_sha256"]):
        status = "unverified"
    elif result["old_sha256"] == result["new_sha256"]:
        status = "unchanged"
    else:
        status = "changed"
    result["status"] = status

    if status == "changed" and old["path"] != new["path"]:
        result["old_path"] = old["path"]

    if status in {"added", "changed"} and member.get("type") == "pe":
        available = import_table_observed(member) and (old is None or import_table_observed(old))
        result["import_comparison"] = "observed" if available else "missing import table"
        if available:
            before = import_map(old) if old else {}
            after = import_map(new)
            result["added_imports"] = [after[key] for key in sorted(after.keys() - before.keys())]
            result["removed_imports"] = [before[key] for key in sorted(before.keys() - after.keys())]
    previous_bindings = old.get("module_bindings", []) if old else []
    current_bindings = new.get("module_bindings", []) if new else []
    if current_bindings != previous_bindings:
        result["added_module_bindings"] = [binding for binding in current_bindings if binding not in previous_bindings]
        result["removed_module_bindings"] = [binding for binding in previous_bindings if binding not in current_bindings]
    if status == "changed" and old and new:
        before, after = container_names(old), container_names(new)
        for kind, index_available in (
            ("pak", "directory" in old.get("pak", {}) and "directory" in new.get("pak", {})),
            ("iostore", "iostore_directory" in old and "iostore_directory" in new),
        ):
            if index_available:
                result[kind + "_name_changes"] = {
                    "added": sorted(after[kind] - before[kind]), "removed": sorted(before[kind] - after[kind])
                }
    return result


def finding_key(finding):
    """Keep meaningful evidence, ignoring positions that move when a file is rebuilt."""
    evidence = finding.get("evidence")
    if isinstance(evidence, dict):
        evidence = [evidence]
    if isinstance(evidence, list):
        evidence = sorted({
            tuple(str(row.get(k, "")) for k in ("module", "symbol", "match", "string", "context", "literal_path"))
            for row in evidence if isinstance(row, dict)
        })
    return finding["path"].casefold(), finding["rule"], repr(evidence)


def release_delta(baseline, candidate):
    old, old_ambiguous = unique_members(baseline)
    new, new_ambiguous = unique_members(candidate)
    excluded = set(old_ambiguous + new_ambiguous)
    changes = [describe_change(old.get(key), new.get(key)) for key in sorted(old.keys() | new.keys()) if key not in excluded]
    baseline_urls = {row["url"] for row in baseline["links"]}
    baseline_locations = {(row["path"].casefold(), row["url"]) for row in baseline["links"]}
    candidate_urls = {row["url"] for row in candidate["links"]}
    old_findings = {finding_key(row) for row in baseline["findings"]}
    previous_roles = {
        (row["path"].casefold(), row["url"], binding["manifest"].casefold(), binding["module"])
        for row in baseline["links"] for binding in row.get("module_bindings", [])
    }
    return {
        "baseline": {k: baseline[k] for k in ("file", "sha256", "hashed_members", "member_count")},
        "candidate_sha256": candidate["sha256"],
        "members_by_status": dict(Counter(row["status"] for row in changes)),
        "excluded_duplicate_paths": sorted(excluded),
        "changed_members": [row for row in changes if row["status"] != "unchanged" or row.get("added_module_bindings") or row.get("removed_module_bindings")],
        "new_urls": sorted(candidate_urls - baseline_urls),
        "removed_urls": sorted(baseline_urls - candidate_urls),
        "new_url_locations": [
            row for row in candidate["links"] if (row["path"].casefold(), row["url"]) not in baseline_locations
        ],
        "url_strings_in_new_module_bindings": [
            row for row in candidate["links"]
            if any(
                (row["path"].casefold(), row["url"], binding["manifest"].casefold(), binding["module"]) not in previous_roles
                for binding in row.get("module_bindings", [])
            )
        ],
        "new_findings": [row for row in candidate["findings"] if finding_key(row) not in old_findings],
    }

