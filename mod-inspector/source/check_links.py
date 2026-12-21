"""Review ZIP-scanner URL evidence against offline reputation lists and URL traits."""
import argparse
import base64
from collections import defaultdict
import csv
import hashlib
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.parse import unquote, urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from coverage_gate import combine


MAX_FEED_BYTES = 64 * 1024 * 1024
MAX_PROVIDER_RESPONSE = 1024 * 1024
IANA_REGISTRY = Path(__file__).with_name("iana-special-use-domains.csv")
CODE_EXTENSION = {".exe", ".dll", ".msi", ".scr", ".ps1", ".bat", ".cmd", ".vbs", ".hta", ".jar", ".sh"}
ARCHIVE_EXTENSION = {".zip", ".7z", ".rar", ".gz"}
NAMESPACES = {
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "http://ns.adobe.com/xap/1.0/",
    "http://purl.org/dc/elements/1.1/",
    "http://ns.adobe.com/photoshop/1.0/",
    "http://ns.adobe.com/xap/1.0/mm/",
    "http://ns.adobe.com/xap/1.0/sType/ResourceEvent#",
}


def special_use_registry(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        domains = {}
        for row in csv.DictReader(stream):
            domain = row["Name"].split()[0].lower().rstrip(".")
            domains[domain] = row["Reference"]
    return domains


SPECIAL_USE = special_use_registry(IANA_REGISTRY)
IANA_REFERENCE = "https://www.iana.org/assignments/special-use-domain-names/"


def special_use(host):
    labels = host.split(".")
    for i in range(len(labels)):
        suffix = ".".join(labels[i:])
        if suffix in SPECIAL_USE:
            return {"registered_name": suffix, "definition": SPECIAL_USE[suffix], "reference": IANA_REFERENCE}
    return None


def url_key(url):
    """Normalize only scheme, host and default port. Preserve origin path and query."""
    if any(ord(char) <= 32 or ord(char) == 127 for char in url):
        raise ValueError("URL contains whitespace or a control character")
    parts = urlsplit(url)
    host = parts.hostname
    if parts.scheme.lower() not in {"http", "https"} or not host:
        raise ValueError("missing HTTP(S) origin")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URL contains user information before its actual host")
    if "\\" in parts.netloc or "%" in parts.netloc:
        raise ValueError("URL authority contains escaped or ambiguous characters")
    host = host.encode("idna").decode("ascii").casefold().rstrip(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if len(host) > 253 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split(".")):
            raise ValueError("URL hostname does not have valid DNS labels")
        if all(label.isdecimal() or re.fullmatch(r"0x[0-9a-f]+", label) for label in host.split(".")):
            raise ValueError("URL hostname resembles an ambiguous numeric IP address")
    port = parts.port
    if (parts.scheme.lower(), port) in {("http", 80), ("https", 443)}:
        port = None
    return parts.scheme.lower(), host, port, parts.path or "/", parts.query


def load_feed(label, path, format_name="one URL per line"):
    with path.open("rb") as stream:
        content = stream.read(MAX_FEED_BYTES + 1)
    if len(content) > MAX_FEED_BYTES:
        raise ValueError(f"feed {label} exceeds the reading limit")
    lookup = {}
    skipped = 0
    lines = content.decode("utf-8-sig").splitlines()
    if format_name == "URLhaus CSV":
        # Full exports label their header with a leading # and include banner lines.
        header = next((i for i, line in enumerate(lines) if line.lstrip("# ").startswith(("id,", '"id",'))), None)
        if header is None:
            raise ValueError(f"URLhaus feed {label} has no recognizable header")
        lines[header] = lines[header].lstrip("# ")
        reader = csv.DictReader(line for line in lines[header:] if line.strip() and not line.startswith("#"))
        required = {"id", "url", "url_status", "threat", "dateadded"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"URLhaus feed {label} is missing one or more required fields")
        records = (
            (row.get("url") or "", {key: (row.get(key) or "")[:250] for key in ("id", "url_status", "threat", "dateadded", "last_online")})
            for row in reader
        )
    else:
        records = ((line.strip(), {}) for line in lines if line.strip() and not line.lstrip().startswith("#"))
    for candidate, evidence in records:
        try:
            lookup.setdefault(url_key(candidate), evidence)
        except ValueError:
            skipped += 1
    if not lookup:
        raise ValueError(f"feed {label} has no valid HTTP(S) entries")
    metadata = {"label": label, "file": path.name, "format": format_name, "sha256": hashlib.sha256(content).hexdigest(),
                "distinct_urls": len(lookup), "invalid_records": skipped}
    return metadata, lookup


def load_domains(label, path):
    with path.open("rb") as src:
        raw = src.read(8388609)
    if len(raw)>8388608:
        raise ValueError("domain list exceeds 8 MiB")
    domains=set()
    ignored=0
    valid=re.compile(r"[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63})+")
    for line in raw.decode("utf-8-sig").splitlines():
        name=line.strip().lower().rstrip(".")
        if not name or name.startswith("#"):
            continue
        if len(name)>253 or not valid.fullmatch(name):
            ignored+=1
        else:
            domains.add(name)
        if len(domains)>300000:
            raise ValueError("domain list too large")
    if not domains:
        raise ValueError("no usable domains")
    return {"label":label,"file":path.name,"format":"domain suffixes",
            "sha256":hashlib.sha256(raw).hexdigest(),"distinct_domains":len(domains),
            "invalid_records":ignored},domains


def assess(url, locations, feeds):
    results = []
    response = {"url": url, "locations": locations, "signals": results, "reputation_matches": []}

    def signal(level, reason):
        results.append({"level": level, "why": reason})

    try:
        scheme, host, port, path, _ = key = url_key(url)
    except ValueError as exc:
        signal("review", str(exc))
        response["reputation"] = "not looked up because URL parsing failed"
        return response

    response["host"] = host
    response["reputation_matches"] = [metadata["label"] for metadata, entries in feeds if key in entries]
    response["reputation_evidence"] = [
        {"feed": metadata["label"], **entries[key]} for metadata, entries in feeds if key in entries
    ]
    response["reputation"] = ("exact URL match" if response["reputation_matches"] else "no exact match in supplied feeds") if feeds else "not checked; no reputation feed supplied"
    if response["reputation_matches"]:
        signal("review", "The exact URL appears in a supplied threat feed. That does not establish what the URL serves today.")

    for metadata,entries in feeds:
        if metadata.get("format")!="domain suffixes":
            continue
        labels=host.split(".")
        for i in range(1 if re.fullmatch("[0-9.]+",host) else len(labels)-1):
            suffix=".".join(labels[i:])
            if suffix in entries:
                response["reputation_matches"].append(metadata["label"])
                response["reputation_evidence"].append({"feed":metadata["label"],"domain":suffix})
                response["reputation"]="host or parent domain match"
                signal("review", "The host matches the listed domain "+suffix+". Verify the specific URL.")
                break

    if url in NAMESPACES:
        signal("context", "Exact match to a known RDF/XMP namespace identifier. The string alone is not evidence of a request.")
        return response
    definition = special_use(host)
    if definition:
        response["special_use"] = definition
        signal("context", "Hostname matches the IANA special-use registry. It is excluded from external lookups.")
    extension = PurePosixPath(unquote(path)).suffix.lower()
    if extension in CODE_EXTENSION:
        signal("review", f"Decoded URL path ends in {extension}, a code or executable extension.")
    elif extension in ARCHIVE_EXTENSION:
        signal("context", f"Decoded URL path ends in {extension}. Archive contents were not retrieved.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if host == "localhost" or host.endswith((".local", ".localhost", ".internal")):
            signal("review", "URL targets a local or internal hostname.")
        if re.search(r"(^|\.)xn--", host):
            signal("context", "Hostname contains an internationalized label.")
    else:
        signal("review", "Hostname is a non-public IP address." if not address.is_global else "URL uses a literal public IP address as its hostname.")
    if port:
        signal("context", f"An explicit non-default port is present ({port}).")
    if scheme == "http":
        signal("context", "URL uses HTTP. Its presence does not show that the mod calls it.")
    if not results:
        signal("context", "Ordinary URL syntax. The string alone does not establish that the mod contacts it.")
    return response


def check_reports(reports, feeds):
    groups = defaultdict(list)
    for report in reports:
        if "links" not in report:
            raise ValueError("input report predates the URL handoff. Scan the ZIPs again.")
        delta = report.get("comparison")
        new_urls = set(delta["new_urls"]) if delta else set()
        new_sources = {(row["path"].casefold(), row["url"]) for row in delta["new_url_locations"]} if delta else set()
        new_bindings = {(row["path"].casefold(), row["url"]) for row in delta.get("url_strings_in_new_module_bindings", [])} if delta else set()
        for link in report["links"]:
            location = {"archive": report["file"], "archive_sha256": report["sha256"],
                        **{name: value for name, value in link.items() if name != "url"}}
            if delta:
                if link["url"] in new_urls:
                    status = "new URL"
                elif (link["path"].casefold(), link["url"]) in new_sources:
                    status = "new source file for existing URL"
                else:
                    status = "seen in the baseline source file"
                location["release_comparison"] = {
                    "status": status, "baseline_sha256": delta["baseline"]["sha256"],
                    "new_module_binding": (link["path"].casefold(), link["url"]) in new_bindings,
                }
            groups[link["url"]].append(location)
    return [assess(url, locations, feeds) for url, locations in sorted(groups.items())]


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def allow_reputation_lookup(url):
    _, host, _, _, query = url_key(url)
    if query or "?" in url or "#" in url:
        raise ValueError("External lookup skips URLs with queries or fragments.")
    if special_use(host) or "." not in host or host.endswith(".internal"):
        raise ValueError("External lookup skips local, internal and reserved hostname suffixes.")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return
    if not addr.is_global:
        raise ValueError("External lookup skips non-public IP addresses.")


def existing_virustotal_report(url, api_key, opener):
    """GET an existing report from the fixed provider, without following redirects."""
    allow_reputation_lookup(url)
    identifier = base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii").rstrip("=")
    request = Request(
        "https://www.virustotal.com/api/v3/urls/" + identifier,
        headers={"x-apikey": api_key, "Accept": "application/json"}, method="GET",
    )
    try:
        with opener.open(request, timeout=10) as response:
            data = response.read(MAX_PROVIDER_RESPONSE + 1)
    except HTTPError as exc:
        meanings = {401: "authentication failed", 403: "access denied", 404: "no existing report", 429: "rate limited"}
        return {"status": meanings.get(exc.code, "provider refused the request"), "http_status": exc.code}
    except (URLError, OSError):
        return {"status": "provider unavailable"}
    if len(data) > MAX_PROVIDER_RESPONSE:
        return {"status": "provider response exceeds size limit"}
    try:
        result = json.loads(data)["data"]
        attrs = result["attributes"]
        stats = {key: attrs["last_analysis_stats"][key] for key in ("malicious", "suspicious", "harmless", "undetected", "timeout")
                 if type(attrs["last_analysis_stats"].get(key)) is int and attrs["last_analysis_stats"][key] >= 0}
        if not stats:
            return {"status": "report has no usable verdict counts"}
        date = attrs.get("last_analysis_date")
        report_id = result.get("id", "")
        engines = []
        for name, verdict in attrs.get("last_analysis_results", {}).items():
            if isinstance(verdict, dict) and verdict.get("category") in {"malicious", "suspicious"}:
                engines.append({"engine": name[:140], "category": verdict["category"],
                                "result": str(verdict.get("result", ""))[:200]})
        return {
            "status": "existing report retrieved",
            "last_analysis_utc_epoch": date if type(date) is int and date > 0 else None,
            "report_id": report_id if isinstance(report_id, str) and re.fullmatch(r"[0-9a-f]{64}", report_id) else None,
            "analysis_stats": stats, "flagged_engines": engines,
        }
    except (AttributeError, KeyError, TypeError, ValueError):
        return {"status": "provider response did not match the expected report format"}


def add_existing_reports(inspected, selected, api_key, opener):
    by_url = {row["url"]: row for row in inspected}
    for url in selected:
        allow_reputation_lookup(url)
        if url not in by_url:
            raise ValueError("A requested external lookup URL was not present in the input reports.")
    paused = False
    for url in dict.fromkeys(selected):
        row = by_url[url]
        result = {"status": "skipped after earlier provider failure"} if paused else existing_virustotal_report(url, api_key, opener)
        row["virustotal_existing_report"] = result
        stats = result.get("analysis_stats", {})
        if stats.get("malicious", 0) or stats.get("suspicious", 0):
            row["signals"].append({"level": "review", "why": "An existing VirusTotal report contains malicious or suspicious engine verdicts. See the recorded date and engine evidence."})
        paused |= result.get("http_status") in {401, 403, 429}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip_report", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--unreal-report", action="append", type=Path, default=[],
                        help="Locally generated extraction report for a matching package SHA-256.")
    parser.add_argument("--gate", action="store_true", help="Exit 3 on review or incomplete static coverage.")
    parser.add_argument("--feed", action="append", nargs=2, metavar=("LABEL", "FILE"), default=[],
                        help="Local UTF-8 file with one known-malicious URL per line. URLs are never contacted.")
    parser.add_argument("--urlhaus-csv", action="append", nargs=2, metavar=("LABEL", "FILE"), default=[],
                        help="Local URLhaus CSV export with threat, reported status and last-online date.")
    parser.add_argument("--lookup-url", action="append", default=[], metavar="EXACT_URL",
                        help="Send this exact reported URL to VirusTotal to retrieve an existing report. Requires MODSCAN_VT_API_KEY. Does not submit a scan.")
    args = parser.parse_args()
    if args.output.resolve() in {args.zip_report.resolve(), *(p.resolve() for p in args.unreal_report),
                                 *(Path(path).resolve() for _, path in args.feed + args.urlhaus_csv)}:
        parser.error("output must differ from inputs")
    if len(set(args.lookup_url)) > 4:
        parser.error("select at most four exact URLs per run")
    try:
        feeds = [load_feed(label, Path(path)) for label, path in args.feed]
        feeds.extend(load_feed(label, Path(path), "URLhaus CSV") for label, path in args.urlhaus_csv)
        reports = json.loads(args.zip_report.read_text("utf-8"))["archives"]
        audits = [json.loads(path.read_text("utf-8")) for path in args.unreal_report]
        inspected = check_reports(reports + [a["archives"][0] for a in audits], feeds)
        assessments = combine(reports, audits, inspected)
        if args.lookup_url:
            key = os.environ.get("MODSCAN_VT_API_KEY")
            if not key:
                raise ValueError("MODSCAN_VT_API_KEY must be set for an external lookup")
            add_existing_reports(inspected, args.lookup_url, key, build_opener(NoRedirects()))
            assessments = combine(reports, audits, inspected)
    except (ValueError, KeyError, OSError, csv.Error, TypeError, IndexError, AttributeError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as out:
        network = ("explicitly selected URLs sent to VirusTotal for existing reports only"
                   if args.lookup_url else "offline; no reputation provider contacted")
        json.dump({"schema_version": 1, "feeds": [metadata for metadata, _ in feeds],
                   "special_use_registry": {"source": IANA_REFERENCE, "entries": len(SPECIAL_USE),
                                            "sha256": hashlib.sha256(IANA_REGISTRY.read_bytes()).hexdigest()},
                   "network": network, "contacts_extracted_urls": False,
                   "packages": assessments, "links": inspected}, out, indent=2)
        out.write("\n")
    to_review = sum(any(rule["level"] == "review" for rule in row["signals"]) for row in inspected)
    print(f"{len(inspected)} unique URLs | {to_review} review | {len(feeds)} offline reputation feeds")
    for row in assessments:
        print(f"{row['file']} | {row['status']} | {len(row['coverage_gaps'])} unresolved gaps | "
              f"{len(row['verified_extractions'])} reconciled Unreal containers")
    if args.gate and any(row["status"] != "no_static_alerts" for row in assessments):
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

