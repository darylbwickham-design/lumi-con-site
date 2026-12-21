"""The selected browser File is immutable. Use small, seekable reads from the worker."""
import io
from types import SimpleNamespace
from js import selectedFile, readSlice, progress
from hybrid import assess, encode


class LocalReader(io.RawIOBase):
    def __init__(self, size):
        self.size = size
        self.pos = 0
        self.hashed = False

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        new = (0, self.pos, self.size)[whence] + offset
        if new < 0:
            raise ValueError("invalid offset")
        self.pos = new
        return new

    def readinto(self, target):
        count = min(len(target), self.size - self.pos)
        if count <= 0:
            return 0
        data = readSlice(self.pos, self.pos + count).to_py()
        if len(data) != count:
            raise OSError("File changed or could not be read")
        target[:count] = data
        self.pos += count
        progress(self.hashed, self.pos, self.size)
        self.hashed |= self.pos == self.size
        return count


class LocalFile:
    name = selectedFile.name
    size = int(selectedFile.size)

    def stat(self):
        return SimpleNamespace(st_size=self.size)

    def as_posix(self):
        return self.name

    def __str__(self):
        return self.name

    def open(self, mode):
        if mode != "rb":
            raise ValueError("read only")
        return io.BufferedReader(LocalReader(self.size), 256 * 1024)


from yara_browser import BrowserPool
pool=BrowserPool()
import js
from pathlib import Path
from check_links import load_feed, load_domains
feeds=[]
status=str(js.reputationStatus)
missing=[]
if status in ("refreshed","local"):
    requested=[("OpenPhish Community","links.txt",load_feed),("HaGeZi TIF Mini","domains.txt",load_domains)] if status=="refreshed" else [("Selected URL list","links.txt",load_feed)]
    for label,name,load in requested:
        try:
            meta,entries=load(label,Path(name))
            if status=="refreshed":
                meta["retrieved_utc"]=str(js.reputationTime)
            feeds.append((meta,entries))
            if meta["invalid_records"]:
                missing.append(label)
        except (OSError,ValueError,UnicodeError):
            missing.append(label)
    if missing:
        status="partial" if feeds else "failed"
report=assess(LocalFile(),pool=pool,feeds=feeds)
report["link_refresh"]=status
if status in ("failed","partial"):
    report["decision"]="hold"
    if report["status"]=="no_static_alerts":
        report["status"]="incomplete"
    report["counts"]["gaps"]+=1
    report["gaps"].insert(0,{"path":", ".join(missing),"rule":"FEED_UNAVAILABLE",
        "why":"The selected list was unavailable or could not be read in full. Check the connection or select a valid local list."})
    report["gaps"]=report["gaps"][:report["evidence_limit"]]
encode(report)
