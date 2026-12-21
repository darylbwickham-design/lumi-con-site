"""Offline third pass. The operator supplies trusted rule text and hash lists only."""
from collections import Counter
import hashlib
from pathlib import Path
import re
import time
import zipfile


class DefinitionPool:
    """One pool per job. No submission to a remote service or execution of member bytes."""
    def __init__(self, feeds=(), rules=(), max_age_days=14):
        if not feeds and not rules:
            raise ValueError("provide local definitions")
        if len(feeds)+len(rules)>16:
            raise ValueError("too many definition files")
        self.feeds, self.engines, self.sources = [], [], []
        self.cache = {}
        self.matches = []
        self.gaps = []
        self.counts = Counter()
        self.deadline = None
        if not 1 <= max_age_days <= 365:
            raise ValueError("invalid definition age limit")
        for kind, files in (("hash", feeds), ("yara", rules)):
            for path in files:
                stat = path.stat()
                if stat.st_size > 64*1024*1024 or not path.is_file():
                    raise ValueError("oversized or missing definition file")
                raw = path.read_bytes()
                meta = {"file": path.name, "format": kind, "sha256": hashlib.sha256(raw).hexdigest(),
                        "mtime": int(stat.st_mtime)}
                if not -300 <= time.time()-stat.st_mtime <= max_age_days*86400:
                    self.gaps.append({"file": path.name, "reason": "definition snapshot timestamp outside freshness window"})
                if kind == "hash":
                    hashes = set()
                    ignored = 0
                    for line in raw.decode("utf-8-sig").splitlines():
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        token = re.split(r"[;,\s]", line, 1)[0].lower()
                        if len(token) in (32,40,64) and re.fullmatch("[a-f0-9]+",token):
                            hashes.add(token)
                            if len(hashes)>1000000:
                                raise ValueError("too many hash indicators")
                        else:
                            ignored += 1
                    if not hashes or len(hashes)>1000000:
                        raise ValueError("unsupported or empty hash list")
                    meta.update(entries=len(hashes), ignored=ignored)
                    if ignored:
                        self.gaps.append({"file":path.name,"reason":"unparsed hash rows", "count":ignored})
                    self.feeds.append((path.name,hashes))
                else:
                    import yara
                    if path.suffix.lower()==".zip":
                        import io
                        with zipfile.ZipFile(io.BytesIO(raw)) as z:
                            entries=[f for f in z.infolist() if f.filename.endswith((".yar",".yara"))]
                            if len(entries)!=1 or entries[0].file_size>64*1024*1024:
                                raise ValueError("expected one bounded YARA rules file")
                            raw=z.read(entries[0])
                    engine=yara.compile(source=raw.decode("utf-8-sig"),includes=False)
                    meta.update(version=yara.__version__, entries=sum(1 for _ in engine))
                    if not meta["entries"]:
                        raise ValueError("empty rule set")
                    self.engines.append((path.name,engine))
                self.sources.append(meta)

    def large(self, archive, entry, path, digest, secondary):
        """Spool a single bounded raw member to an anonymous, non-executable mapping."""
        import tempfile
        import mmap
        if entry.file_size > 1024**3 or self.cache.get(digest,{}).get("tested"):
            return self.observe(path,digest,None,secondary)
        check=hashlib.sha256()
        with tempfile.TemporaryFile() as temp, archive.open(entry) as reader:
            for block in iter(lambda:reader.read(1024**2), b""):
                if temp.tell()+len(block)>entry.file_size:
                    raise ValueError("member changed length during definition scan")
                temp.write(block)
                check.update(block)
            if check.hexdigest()!=digest:
                raise ValueError("member changed during definition scan")
            temp.flush()
            with mmap.mmap(temp.fileno(),0,access=mmap.ACCESS_READ) as body:
                self.observe(path,digest,body,secondary)

    def observe(self, path, digest, body, secondary=(), container=False):
        self.counts["objects"] += 1
        if self.deadline is None:
            self.deadline=time.monotonic()+180
        if digest not in self.cache:
            self.cache[digest]={"matches":[], "tested":False}
        obj=self.cache[digest]
        if obj["tested"]:
            self.counts["reused"]+=1
        else:
            ids={"sha256":digest}
            if self.feeds and body is not None and not secondary:
                secondary=(hashlib.md5(body).hexdigest(),hashlib.sha1(body).hexdigest())
            if secondary:
                ids.update(md5=secondary[0],sha1=secondary[1])
            for feed,hashes in self.feeds:
                for alg,value in ids.items():
                    if value in hashes:
                        obj["matches"].append({"feed":feed,"indicator":alg})
            if body is not None:
                completed = 0
                for label,engine in self.engines:
                    if time.monotonic()>self.deadline:
                        self.gaps.append({"file":path,"reason":"definition time budget reached"})
                        break
                    try:
                        hits=engine.match(data=body,timeout=getattr(self,"file_timeout",10))
                    except Exception as exc:
                        self.gaps.append({"file":path,"reason":type(exc).__name__,"feed":label})
                        continue
                    completed += 1
                    self.counts["rule_scans"]+=1
                    for hit in hits[:32]:
                        credit={k:str(v)[:400] for k,v in (getattr(hit,"meta",{}) or {}).items()
                                if k in {"author","reference","license","source"}}
                        obj["matches"].append({"feed":label,"indicator":hit.rule,**credit})
                    if len(hits)>32:
                        self.gaps.append({"file":path,"reason":"match details truncated"})
                obj["tested"] = completed == len(self.engines)
            elif self.engines and not container:
                self.gaps.append({"file":path,"reason":"hash only, no buffered bytes for YARA"})
        if obj["matches"]:
            self.matches.append({"path":path,"sha256":digest,"hits":obj["matches"][:48]})

    def report(self):
        return {"sources":self.sources,"counts":dict(self.counts),"unique":len(self.cache),
                "match_count":len(self.matches),"matches":self.matches[:64],
                "gap_count":len(self.gaps),"gaps":self.gaps[:32],
                "scope":"Hash checks on ZIP and readable members. YARA, when supplied, on raw readable members up to 1 GiB. No cloud upload."}
