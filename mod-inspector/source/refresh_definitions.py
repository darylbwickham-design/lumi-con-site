"""Fetch only public definition files into a new operator-selected directory. No target input."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.request import Request,urlopen
from urllib.parse import urlsplit

from definitions import DefinitionPool


def fetch(url,limit):
    with urlopen(Request(url,headers={"User-Agent":"Satisfactory-Mod-Inspector"}),timeout=45) as response:
        final=urlsplit(response.geturl())
        if final.scheme!="https" or final.hostname not in {"github.com","api.github.com",
           "raw.githubusercontent.com","release-assets.githubusercontent.com","objects.githubusercontent.com"}:
            raise ValueError("unexpected definition host")
        data=response.read(limit+1)
        if not data or len(data)>limit:
            raise ValueError("invalid definition size")
        return data

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("destination",type=Path)
    args=ap.parse_args()
    if args.destination.exists():
        raise ValueError("select a new snapshot directory")
    manifest=json.loads(fetch("https://api.github.com/repos/YARAHQ/yara-forge/releases/latest",1048576))
    asset,=[a for a in manifest["assets"] if a["name"]=="yara-forge-rules-full.zip"]
    url=asset["browser_download_url"]
    if not re.fullmatch(r"https://github\.com/YARAHQ/yara-forge/releases/download/[A-Za-z0-9._-]+/yara-forge-rules-full\.zip", url):
        raise ValueError("unexpected YARA release location")
    raw=fetch(url,16*1024*1024)
    if "sha256:"+hashlib.sha256(raw).hexdigest()!=asset["digest"]:
        raise ValueError("release checksum mismatch")
    hashes=fetch("https://raw.githubusercontent.com/Neo23x0/signature-base/master/iocs/hash-iocs.txt",32*1024*1024)
    dest=args.destination
    dest.mkdir(parents=True)
    rules=dest/"forge-full.zip"
    indicators=dest/"hash-iocs.txt"
    rules.write_bytes(raw)
    indicators.write_bytes(hashes)
    pool=DefinitionPool([indicators],[rules])
    if pool.gaps:
        raise ValueError("snapshot incomplete, retain previous definitions")
    info=json.dumps({"release":manifest["tag_name"],"sources":pool.sources},indent=2)
    (dest/"manifest.json").write_text(info,encoding="utf-8")
    print(info)

if __name__=="__main__":
    main()
