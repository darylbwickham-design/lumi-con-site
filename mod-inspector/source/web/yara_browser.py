"""Browser-only adapter. All calls run inside the same disposable offline worker."""
import hashlib
import io
import json
from pathlib import Path
import re
from types import SimpleNamespace
import zipfile

from js import Uint8Array, compileRules, scanRules, announce
from pyodide.ffi import to_js
from definitions import DefinitionPool


class BrowserEngine:
    def __init__(self, profile, path):
        raw=path.read_bytes()
        if profile["sha256"]!=hashlib.sha256(raw).hexdigest():
            raise ValueError("Rule snapshot hash mismatch")
        if path.suffix==".zip":
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                files=[f for f in archive.infolist() if f.filename.lower().endswith((".yar",".yara"))]
                if len(files)!=1 or files[0].file_size>64*1024**2 or files[0].flag_bits&1:
                    raise ValueError("Expected one readable rule set under 64 MiB")
                raw=archive.read(files[0])
        source=raw.decode("utf-8-sig")
        info=json.loads(compileRules(source))
        # The WASM API exposes no enumerable rule list. Check the Forge declaration
        # count against the pinned native compilation when using the bundled set.
        declarations=len(re.findall(r'(?m)^[ \t]*(?:(?:global|private)[ \t]+)*rule[ \t]+\w+',source))
        if not declarations or ("entries" in profile and declarations!=profile["entries"]):
            raise ValueError("Rule count does not match snapshot")
        profile.update(info,entries=declarations)
        self.profile=profile

    def match(self,data,timeout):
        # Pyodide bytes live in the Python heap. Large payloads are already typed arrays.
        payload=to_js(data) if isinstance(data,(bytes,bytearray,memoryview)) else data
        result=json.loads(scanRules(payload,timeout*1000))
        if not result["valid"]:
            raise RuntimeError("Incomplete YARA-X scan")
        self.profile["private_helper_matches"]+=result["private"]
        return [SimpleNamespace(rule=hit["name"],meta=hit["credits"]) for hit in result["hits"]]


class BrowserPool(DefinitionPool):
    @staticmethod
    def oodle(data, n):
        from js import oodle
        return oodle(to_js(data), n).to_py()
    @staticmethod
    def asset_progress(name, i, n):
        import js
        js.setAsset(name, i, n)

    def __init__(self):
        super().__init__([Path("hash-iocs.txt")])
        import time
        self.deadline=time.monotonic()+5280
        manifest=json.loads(Path("manifest.json").read_bytes())
        custom=Path("custom.zip") if Path("custom.zip").exists() else Path("custom.yar")
        if custom.exists():
            path=custom
            profile={"file":path.name,"format":"yara","mtime":int(path.stat().st_mtime),
                     "sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"release":"local"}
        else:
            path=Path("forge-full.zip")
            profile,=[m for m in manifest["sources"] if m["file"]==path.name]
            profile.update(release=manifest["release"])
        import time
        if not -300<=time.time()-profile["mtime"]<=14*86400:
            self.gaps.append({"file":path.name,"reason":"definition snapshot timestamp outside freshness window"})
        profile.update(version="YARA-X 1.25.0",private_helper_matches=0)
        self.engines.append((path.name,BrowserEngine(profile,path)))
        self.sources.append(profile)

    def large(self,archive,entry,path,digest,secondary):
        # No browser filesystem extraction or split scans. Preserve whole-file offsets.
        if entry.file_size>1024**3 or self.cache.get(digest,{}).get("tested"):
            return self.observe(path,digest,None,secondary)
        announce("Preparing a large file for YARA-X")
        check=hashlib.sha256()
        try:
            buffer=Uint8Array.new(entry.file_size)
            offset=0
            with archive.open(entry) as reader:
                for block in iter(lambda:reader.read(2*1024**2),b""):
                    if offset+len(block)>entry.file_size:
                        raise ValueError("unexpected file length")
                    buffer.set(to_js(block),offset)
                    check.update(block)
                    offset+=len(block)
            if offset!=entry.file_size or check.hexdigest()!=digest:
                raise ValueError("unexpected file digest")
        except Exception:
            return self.observe(path,digest,None,secondary)
        self.observe(path,digest,buffer,secondary)
