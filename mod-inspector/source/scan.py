"""Offline, read-only static triage for game ZIPs. Python 3.9+, no dependencies."""
import argparse
from bisect import bisect_left
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys
import tarfile
import zipfile
import zlib

from unreal_blocks import chunks, pak_payload, MAX_ASSET
from release_delta import release_delta
from native_code import inspect_code
from source_review import CPP, cues, review
from zip_guard import MEMBER_LIMIT, STORED_AND_DEFLATE, directory_preflight, local_header_matches, windows_path

MIB = 1024 ** 2
BLOCK = 2 * MIB
MAX_PARSE = 64 * MIB
MAX_TEXT = 8 * MIB
MAX_URLS_PER_FILE = 256
MAX_URLS_PER_SCAN = 20_000
MAX_SCRIPT_MARKERS = 512
ASSET_SUFFIXES = {".uasset", ".uheader", ".uexp", ".ubulk", ".uptnl", ".umap", ".bin"}
MAX_NESTED = 3
MAX_MEMBERS = MEMBER_LIMIT
MAX_TOTAL = 12 * 1024 ** 3
MAX_RATIO = 2000
SCRIPT = set(".ps1 .psm1 .bat .cmd .vbs .vbe .js .jse .mjs .cjs .py .sh .lua .hta .cs .cpp .c .h .hpp .inl".split())
SCRIPT.update(CPP)
TEXT = SCRIPT | set(".md .txt .json .xml .ini .toml .yaml .yml .csv .html .uplugin .uproject .modules .url .cfg".split())
EXEC = set(".dll .exe .sys .scr .msi .com .cpl .ocx .so .dylib".split())
PAYLOAD = EXEC | {".lnk", ".ps1", ".cmd", ".bat", ".vbs", ".hta", ".jse", ".vbe"}
UE_MAGIC = b"-==--==--==--==-"
PAK_MAGIC = b"\xe1\x12\x6f\x5a"
SENTINEL = 0xFFFFFFFF

NETWORK = re.compile(r"(?:invoke-webrequest|invoke-restmethod|start-bitstransfer|\b(?:curl|wget)(?:\.exe)?\s|urlmon|urldownloadtofile|(?:requests|httpx)\.(?:get|post)|urllib\.request|download(?:file|data)(?:async)?\s*\(|\bfetch\s*\(|\b(?:winhttp|wininet|internetopenurl|fhttpmodule)\b)", re.I)
PROCESS = re.compile(r"(?:\bstart-process\b|\binvoke-expression\b|\biex\b|\b(?:powershell|pwsh|mshta|rundll32|regsvr32|wscript|cscript)(?:\.exe)?\b|\bcmd(?:\.exe)?\s+/c\b|\b(?:createprocess|shellexecute|fplatformprocess::createproc)\b|\bsubprocess\.(?:run|popen|call|check_call|check_output)\s*\(|\bos\.system\s*\(|\bchild_process\b|\bprocess\.start\s*\()", re.I)
URL_CHAR = rb"[A-Za-z0-9./_~:%?&=+#@,\-\[\]]"
URL = rb"https?://[A-Za-z0-9\[]" + URL_CHAR + rb"{2,2047}(?!" + URL_CHAR + rb")"
URL_ASCII = re.compile(rb"(?i)" + URL)
URL_WIDE = re.compile(rb"(?i)h\x00t\x00t\x00p\x00(?:s\x00)?:\x00/\x00/\x00(?:"
                      + URL_CHAR + rb"\x00){3,2048}(?!" + URL_CHAR + rb"\x00)")
URL_TEXT = re.compile(URL.decode("ascii"), re.I)
NUMBER_AT_END = re.compile(r"(?i)\.(?:exe|dll|msi|ps1|bat|cmd|scr|vbs)(?:$|[?#])")
IMPORT_NETWORK = re.compile(r"^(?:ws2_32|winsock|winhttp|wininet|urlmon|libcurl|mswsock)\.", re.I)
IMPORT_DOWNLOAD = re.compile(r"^(?:URLDownloadTo(?:File|CacheFile)|WinHttp(?:Open|Connect|OpenRequest|SendRequest|ReadData)|Internet(?:Open|OpenUrl|ReadFile)|Http(?:OpenRequest|SendRequest)|curl_easy_(?:perform|init))", re.I)
IMPORT_PROCESS = re.compile(r"^(?:CreateProcess|ShellExecute|WinExec|NtCreateUserProcess|RtlCreateUserProcess)", re.I)
IMPORT_DYNAMIC = re.compile(r"^(?:LoadLibrary|GetProcAddress|LdrLoadDll)", re.I)
IMPORT_INJECT = re.compile(r"^(?:VirtualAllocEx|WriteProcessMemory|CreateRemoteThread|NtWriteVirtualMemory|NtCreateThreadEx)", re.I)
RULE_REFERENCES = {
    "ZIP_PATH": ["https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file"],
    "ZIP_BUDGET": ["https://cwe.mitre.org/data/definitions/409.html"],
    "ZIP_HEADER_MISMATCH": ["https://pkware.cachefly.net/webdocs/casestudies/APPNOTE.TXT"],
    "PE_DOWNLOAD_AND_PROCESS": ["https://attack.mitre.org/techniques/T1105/"],
    "TEXT_DOWNLOAD_TARGET_LAUNCHED": ["https://attack.mitre.org/techniques/T1105/"],
}
QUOTED_LINE = re.compile(r"""^\s*(?:'(?:[^']|'')*'|"(?:[^"$\x60]|\x60.)*")\s*;?\s*$""")
PS_DOWNLOAD = re.compile(r"^\s*(?:Invoke-WebRequest|iwr)\s+.*?\s-OutFile\s+(?P<path>.+?)\s*$", re.I)
PS_LAUNCH = re.compile(r"^\s*Start-Process\s+(?:-FilePath\s+)?(?P<path>.+?)\s*$", re.I)


def simple_path(token):
    """Accept a standalone path literal. Leave variable and expression analysis open."""
    value = token.strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
        value = value[1:-1]
    elif " " in value:
        return None
    if not re.fullmatch(r"[A-Za-z0-9._ /\\:\-]{1,240}", value):
        return None
    return value.replace("\\", "/").removeprefix("./").casefold()


def file_type(head, suffix):
    if head[:2] == b"MZ":
        return "pe"
    if head.startswith(b"\x7fELF"):
        return "elf"
    if head[:4] in (b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe"):
        return "mach-o"
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")) or suffix in {".zip", ".jar"}:
        return "zip"
    if head.startswith(b"\x1f\x8b"):
        return "gzip"
    if head[257:262] == b"ustar" or suffix == ".tar":
        return "tar"
    if head.startswith((b"7z\xbc\xaf\x27\x1c", b"Rar!", b"BZh", b"\xfd7zXZ\0", b"\x28\xb5\x2f\xfd")):
        return "other archive"
    if head.startswith(b"L\0\0\0\x01\x14\x02\0\0\0\0\0\xc0\0\0\0\0\0\0F"):
        return "windows shortcut"
    if head.startswith(UE_MAGIC) or suffix == ".utoc":
        return "unreal toc"
    if suffix == ".pak":
        return "unreal pak"
    if suffix == ".ucas":
        return "unreal data"
    if suffix in ASSET_SUFFIXES:
        return "game asset"
    if suffix in EXEC:
        return "unknown executable"
    if head.startswith(b"\x89PNG\r\n\x1a\n") or head[:3] == b"\xff\xd8\xff" or (head[:4] in (b"RIFF", b"RF64") and head[8:12] in (b"WAVE", b"WEBP")):
        return "media"
    if suffix in TEXT or head.startswith((b"#!", b"<?xml", b"\xff\xfe", b"\xfe\xff")):
        return "text"
    if head and all(b in b"\t\n\r" or 32 <= b <= 126 for b in head[:512]):
        return "text"
    return "unknown"


def offsets(fmt, data, position):
    return struct.unpack_from("<" + fmt, data, position)


def cstring(data, pos):
    # Decorated C++ names from the Unreal import libraries can exceed 260 bytes.
    end = data.find(b"\0", pos, pos + 8192)
    if not 0 <= pos < end:
        raise ValueError("unterminated PE import name")
    return data[pos:end].decode("ascii")


def pe_imports(data, slots=None):
    pe, = offsets("I", data, 0x3C)
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("missing Windows PE signature")
    machine, section_count, _, _, _, optional_size, flags = offsets("HHIIIHH", data, pe + 4)
    if not 1 <= section_count <= 96:
        raise ValueError("invalid PE section count")
    optional = pe + 24
    magic, = offsets("H", data, optional)
    if magic not in (0x10B, 0x20B):
        raise ValueError("unsupported PE optional header format")
    wide = magic == 0x20B
    directories = optional + (112 if wide else 96)
    count, = offsets("I", data, directories - 4)
    size_headers, = offsets("I", data, optional + 60)
    image_base, = offsets("Q" if wide else "I", data, optional + (24 if wide else 28))
    sections = [
        offsets("4I", data, optional + optional_size + 40 * i + 8)
        for i in range(section_count)
    ]

    def file_offset(rva):
        if 0 <= rva < min(size_headers, len(data)):
            return rva
        for _, address, raw_size, start in sections:
            if 0 <= rva - address < raw_size and start + rva - address < len(data):
                return start + rva - address
        raise ValueError("PE import address does not map to file bytes")

    def entries(directory_id, delayed=False):
        entry = directories + directory_id * 8
        if directory_id >= count or entry + 8 > optional + optional_size:
            return
        table, size = offsets("II", data, entry)
        if not table or not size:
            return
        stride = 32 if delayed else 20
        for i in range(min(1024, size // stride)):
            fields = offsets("8I" if delayed else "5I", data, file_offset(table + i * stride))
            if not any(fields):
                break
            if delayed:
                address_base = 0 if fields[0] & 1 else image_base
                library_rva = fields[1] - address_base
                thunk_rva = (fields[4] or fields[3]) - address_base
                iat = fields[3] - address_base
            else:
                library_rva, thunk_rva = fields[3], fields[0] or fields[4]
                iat = fields[4]
                address_base = 0
            module_at = file_offset(library_rva)
            module = cstring(data, module_at)
            yield ("module", module, module_at, delayed)
            if thunk_rva <= 0:
                continue
            width = 8 if wide else 4
            for j in range(8192):
                at = file_offset(thunk_rva + j * width)
                value, = offsets("Q" if wide else "I", data, at)
                if not value:
                    break
                if value >> (width * 8 - 1):
                    name_at, symbol = at, "ordinal #" + str(value & 0xFFFF)
                else:
                    name_at = file_offset(value - address_base) + 2
                    symbol = cstring(data, name_at)
                if slots is not None and iat > 0:
                    slot = iat + j * width
                    if len(slots) >= 65536 or slot in slots:
                        raise ValueError("excessive or ambiguous PE import bindings")
                    slots[slot] = (module, symbol, delayed)
                yield (module, symbol, name_at, delayed)
            else:
                raise ValueError("PE thunk limit reached")
        if size // stride > 1024:
            raise ValueError("PE import descriptor limit reached")

    return {"machine": hex(machine), "dll": bool(flags & 0x2000), "sections": section_count}, list(entries(1)) + list(entries(13, True))


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, size):
        if not 0 <= size <= len(self.data) - self.pos:
            raise ValueError("truncated Unreal structure")
        result = self.data[self.pos:self.pos + size]
        self.pos += size
        return result

    def number(self):
        return offsets("i", self.take(4), 0)[0]

    def string(self):
        length = self.number()
        if abs(length) > 32768:
            raise ValueError("Unreal string exceeds parser limit")
        size = abs(length) * (2 if length < 0 else 1)
        value = self.take(size)
        if length < 0:
            return value.decode("utf-16-le").rstrip("\0")
        return value.decode("utf-8", errors="replace").rstrip("\0")

    def array(self, fmt):
        count = self.number()
        item_size = struct.calcsize("<" + fmt)
        if not 0 <= count <= MAX_MEMBERS:
            raise ValueError("Unreal index table exceeds parser limit")
        return list(struct.iter_unpack("<" + fmt, self.take(count * item_size)))


def iostore_index(data):
    if len(data) < 144 or data[:16] != UE_MAGIC or data[16] not in range(4, 9):
        raise ValueError("unsupported or invalid IoStore TOC header")
    header, chunks, blocks, block_size, methods, method_size, _, directory_size, partitions = offsets("9I", data, 20)
    flags = data[80]
    seeds, = offsets("I", data, 84)
    overflow, = offsets("I", data, 96)
    if header != 144 or block_size != 12 or chunks > MAX_MEMBERS or not 1 <= partitions <= 64:
        raise ValueError("unexpected IoStore header or block size")
    at = header + chunks * 22 + seeds * 4 + (overflow * 4 if data[16] >= 5 else 0) + block_size * blocks
    method_end = at + methods * method_size
    if method_end > len(data) or methods > 32 or method_size > 256:
        raise ValueError("invalid IoStore compression method table")
    metadata = {
        "version": data[16], "chunks": chunks, "partitions": partitions,
        "encrypted": bool(flags & 2), "signed_flag": bool(flags & 4),
        "compression_methods": [
            data[i:i + method_size].split(b"\0", 1)[0].decode("ascii", "replace")
            for i in range(at, method_end, method_size)
        ] if method_size else [],
    }
    at = method_end
    if flags & 4:
        signature_length, = offsets("i", data, at)
        if signature_length < 0:
            raise ValueError("invalid IoStore signature length")
        at += 4 + signature_length * 2 + blocks * 20
    if flags & 2 or not flags & 8 or not directory_size:
        return metadata, None
    if at + directory_size > len(data):
        raise ValueError("truncated IoStore directory index")
    reader = Reader(data[at:at + directory_size])
    metadata["mount"] = reader.string()
    dirs = reader.array("4I")
    files = reader.array("3I")
    count = reader.number()
    if not 0 <= count <= MAX_MEMBERS:
        raise ValueError("too many IoStore directory names")
    names = [reader.string() for _ in range(count)]
    found = []
    pending = [(0, "")]
    seen_dirs = set()
    seen_files = set()
    while pending and dirs:
        index, prefix = pending.pop()
        if index in seen_dirs or index >= len(dirs):
            raise ValueError("invalid IoStore directory link")
        seen_dirs.add(index)
        name, child, sibling, first = dirs[index]
        folder = prefix if name == SENTINEL else prefix + names[name] + "/"
        if child != SENTINEL:
            pending.append((child, folder))
        if sibling != SENTINEL:
            pending.append((sibling, prefix))
        while first != SENTINEL:
            if first >= len(files) or first in seen_files:
                raise ValueError("invalid IoStore file link")
            seen_files.add(first)
            file_name, first, chunk = files[first]
            if chunk >= chunks:
                raise ValueError("invalid IoStore chunk reference")
            location = header + chunks * 12 + chunk * 10
            length = int.from_bytes(data[location + 5:location + 10], "big")
            found.append({"path": folder + names[file_name], "chunk": chunk, "bytes": length})
    if len(seen_files) != len(files) or len(seen_dirs) != len(dirs):
        raise ValueError("unreachable IoStore directory records")
    mapped = {row["chunk"] for row in found}
    # The container header (FIoChunkId type 6) has no asset path in the index.
    metadata["unlisted_chunk_types"] = dict(Counter(
        str(data[header + i * 12 + 11]) for i in range(chunks) if i not in mapped))
    return metadata, sorted(found, key=lambda x: x["path"])


def pak_footer(tail, size, data):
    for match in reversed(list(re.finditer(re.escape(PAK_MAGIC), tail))):
        off = match.start()
        if off == 0 or off + 44 > len(tail):
            continue
        version, start, length = offsets("IQQ", tail, off + 4)
        absolute = size - len(tail) + off
        if version not in range(1, 16) or not (start <= absolute and length <= absolute - start):
            continue
        result = {"version": version, "index_offset": start, "index_size": length, "encrypted_index": bool(tail[off - 1]) if version >= 4 else False}
        if data is not None and not result["encrypted_index"] and length > 0:
            reader = Reader(data[start:start + length])
            result["mount"] = reader.string()
            result["index_entries"] = reader.number()
            if version >= 10:
                reader.take(8)  # Path hash seed.
                if reader.number():
                    reader.take(36)  # Offset, length and hash of path-hash index.
                if reader.number():
                    directory_at, directory_bytes = offsets("QQ", reader.take(16), 0)
                    reader.take(20)  # Directory index hash.
                    if directory_at + directory_bytes > absolute:
                        raise ValueError("Pak directory index points outside the container")
                    directory = Reader(data[directory_at:directory_at + directory_bytes])
                    directories = directory.number()
                    if not 0 <= directories <= MAX_MEMBERS:
                        raise ValueError("Pak directory count exceeds parser limit")
                    entries = []
                    for _ in range(directories):
                        folder = directory.string()
                        files = directory.number()
                        if not 0 <= files <= MAX_MEMBERS - len(entries):
                            raise ValueError("Pak directory exceeds parser limit")
                        for _ in range(files):
                            name = directory.string()
                            entries.append({"path": folder.rstrip("/") + "/" + name, "entry_location": directory.number()})
                    result["directory"] = entries
                encoded_size = reader.number()
                if not 0 <= encoded_size <= len(reader.data) - reader.pos:
                    raise ValueError("invalid Pak encoded entry buffer")
                encoded = reader.take(encoded_size)
                for entry in result.get("directory", []):
                    position = entry["entry_location"]
                    if not 0 <= position <= len(encoded) - 4:
                        continue
                    bits, = offsets("I", encoded, position)
                    position += 8 if bits & 63 == 63 else 4
                    method = (bits >> 23) & 63
                    encrypted = bool(bits & (1 << 22))
                    width = 4 if bits & (1 << 31) else 8
                    payload_at, = offsets("I" if width == 4 else "Q", encoded, position)
                    payload_size, = offsets("I" if bits & (1 << 30) else "Q", encoded, position + width)
                    entry.update(compression_index=method, encrypted=encrypted, uncompressed_bytes=payload_size)
                    if method and not encrypted and method <= 5 and payload_size <= MAX_ASSET:
                        name_at = off + 44 + (method-1)*32
                        entry.update(record_at=payload_at, codec=tail[name_at:name_at+32].split(b"\0",1)[0].decode("ascii","replace"))
                    if method or encrypted or payload_size > MAX_PARSE:
                        continue
                    # Uncompressed modern records have no compression block array.
                    _, disk_size, original_size, disk_method = offsets("QQQI", data, payload_at)
                    body_at = payload_at + 53
                    if disk_method or disk_size != payload_size or original_size != payload_size or body_at + payload_size > start:
                        raise ValueError("Pak payload does not match its uncompressed entry index")
                    if data[payload_at + 48]:
                        raise ValueError("Pak payload flags disagree with its uncompressed entry index")
                    entry["offset"] = body_at
        return result
    raise ValueError("no recognizable Unreal Pak footer")


class Scan:
    def __init__(self, source, pool=None):
        self.pool = pool
        self.decoder = getattr(pool, "oodle", None)
        self.unreal = Counter()
        self.source = source
        self.inventory = []
        self.findings = []
        self.gaps = []
        self.links = []
        self.dead_budget = MAX_TOTAL
        self.member_count = 0
        self.link_count = Counter()
        self.link_budget_reached = set()

    def record(self, target, kind, code, path, reason, evidence=None):
        item = {"level": kind, "rule": code, "path": path, "why": reason}
        if evidence is not None:
            item["evidence"] = evidence
        if code in RULE_REFERENCES:
            item["references"] = RULE_REFERENCES[code]
        target.append(item)

    def flag(self, kind, code, path, reason, evidence=None):
        self.record(self.findings, kind, code, path, reason, evidence)

    def gap(self, code, path, reason, evidence=None):
        self.record(self.gaps, "coverage", code, path, reason, evidence)

    def add_url(self, path, value, **location):
        if len(self.links) >= MAX_URLS_PER_SCAN or self.link_count[path] >= MAX_URLS_PER_FILE:
            if path not in self.link_budget_reached:
                self.link_budget_reached.add(path)
                self.gap("URL_EVIDENCE_LIMIT", path, "URL evidence limit reached. Remaining occurrences in this file were omitted.", self.link_count[path])
            return False
        self.links.append({"path": path, "url": value, **location})
        self.link_count[path] += 1
        return True

    def inspect_archive(self, stream, prefix="", depth=0, embedded=False):
        shape = directory_preflight(stream)
        head = stream.read(2)
        stream.seek(0)
        if head == b"MZ":
            self.flag("review", "EXECUTABLE_ZIP_WRAPPER", prefix or str(self.source),
                      "ZIP is appended to an executable-shaped wrapper. The wrapper was not run or analyzed as PE code.")
        if shape["prefix_bytes"] and not embedded:
            self.gap("ZIP_PREFIX", prefix or str(self.source), "Bytes precede the ZIP and are outside its member inventory.", shape["prefix_bytes"])
        with zipfile.ZipFile(stream) as archive:
            if len(archive.infolist()) != shape["declared_members"]:
                raise zipfile.BadZipFile("ZIP reader disagrees with preflight member count")
            if archive.comment:
                self.binary_links({"path": prefix + "<archive comment>", "coverage": []}, archive.comment, "ZIP comment")
            self.archive(archive, stream, prefix, depth)
        return shape

    def archive(self, archive, stream, prefix="", depth=0):
        seen = set()
        local = {}
        manifests = []
        tocs = []
        readable = {}
        for entry in archive.infolist():
            self.member_count += 1
            if self.member_count > MAX_MEMBERS:
                self.gap("MEMBER_LIMIT", prefix or str(self.source), "Reached the overall archive member limit.")
                break
            relative = entry.filename.replace("\\", "/")
            path = prefix + relative
            normalized, issues = windows_path(entry.orig_filename)
            if issues:
                self.flag("review", "ZIP_PATH", path, "The archive member has a path unsafe or ambiguous on Windows.", issues)
            if normalized in seen:
                self.flag("review", "ZIP_DUPLICATE", path, "Another member has the same normalized, case-insensitive path.")
            seen.add(normalized)
            if entry.comment:
                self.binary_links({"path": path, "coverage": []}, entry.comment, "ZIP entry comment")
            if stat.S_ISLNK(entry.external_attr >> 16):
                self.flag("review", "ZIP_LINK", path, "The archive marks this entry as a symbolic link.")
            if entry.is_dir():
                if entry.file_size:
                    self.gap("DIRECTORY_DATA", path, "Directory entry contains unexpected file content.", entry.file_size)
                continue
            suffix = PurePosixPath(relative).suffix.lower()
            item = {"path": path, "bytes": entry.file_size, "packed_bytes": entry.compress_size, "coverage": []}
            self.inventory.append(item)
            local.setdefault(normalized, item)
            if entry.flag_bits & 1:
                self.gap("ZIP_ENCRYPTED", path, "Encrypted archive member was not opened.")
                continue
            if entry.compress_type not in STORED_AND_DEFLATE:
                self.gap("ZIP_COMPRESSION", path, "This prototype opens only stored and Deflate ZIP members.", entry.compress_type)
                continue
            if not local_header_matches(stream, entry):
                self.flag("review", "ZIP_HEADER_MISMATCH", path, "Compression, flags, checksum or sizes disagree between the local header and central directory.")
                self.gap("ZIP_HEADER_MISMATCH", path, "Member was not decompressed because ZIP metadata disagrees.")
                continue
            if entry.file_size > self.dead_budget or entry.file_size > max(1, entry.compress_size) * MAX_RATIO:
                self.gap("ZIP_BUDGET", path, "Declared length or expansion ratio exceeds the scan budget.")
                continue
            self.dead_budget -= entry.file_size
            try:
                with archive.open(entry) as member_stream:
                    head = member_stream.read(4096)
                    kind = file_type(head, suffix)
                    item["type"] = kind
                    digest = hashlib.sha256(head)
                    secondary = (hashlib.md5(head), hashlib.sha1(head)) if self.pool and self.pool.feeds else ()
                    parse_cap = MAX_TEXT if kind == "text" else MAX_PARSE
                    keep = (self.pool is not None or kind in ("pe", "zip", "gzip", "tar", "text", "unreal toc", "unreal pak", "game asset", "media", "unknown")) and entry.file_size <= parse_cap
                    data = bytearray(head) if keep else None
                    tail = head[-512:]
                    total = len(head)
                    large_asset_buffer = head if kind in {"game asset", "media", "unknown", "pe", "text"} and not keep else None
                    for block in iter(lambda: member_stream.read(BLOCK), b""):
                        total += len(block)
                        if total > entry.file_size:
                            raise ValueError("member expanded beyond its declared size")
                        digest.update(block)
                        for h in secondary:
                            h.update(block)
                        tail = block[-512:] if len(block) >= 512 else (tail + block)[-512:]
                        if data is not None:
                            data.extend(block)
                        if large_asset_buffer is not None:
                            window = large_asset_buffer + block
                            cutoff = max(0, len(window) - 8192)
                            offset = total - len(window)
                            self.binary_links(item, window, "asset string", offset, cutoff)
                            # Keep enough context for text crossing the next block boundary.
                            large_asset_buffer = window[cutoff:]
                    if large_asset_buffer is not None:
                        self.binary_links(item, large_asset_buffer, "asset string", total - len(large_asset_buffer))
                    if total != entry.file_size:
                        raise ValueError("member length does not match its declared size")
                item["sha256"] = digest.hexdigest()
                if kind in ("unreal toc","unreal data"):
                    readable[normalized] = entry
                if self.pool:
                    other_hashes = tuple(h.hexdigest() for h in secondary)
                    if data is None and self.pool.engines:
                        self.pool.large(archive, entry, path, item["sha256"], other_hashes)
                    else:
                        self.pool.observe(path, item["sha256"], data, other_hashes)
                item["coverage"].append("all member bytes read and hashed; ZIP CRC checked")
                if kind == "pe" and suffix not in EXEC:
                    self.flag("review", "PE_EXTENSION", path, "Windows executable signature disagrees with its filename extension.", "MZ header at byte 0")
                if kind in {"elf", "mach-o"} and suffix not in EXEC:
                    self.flag("review", "EXECUTABLE_EXTENSION", path, "Executable format signature disagrees with the filename extension.", kind)
                if kind == "windows shortcut":
                    why = "A Windows shortcut can point outside a mod folder. Its destination was not resolved."
                    self.flag("review", "SHELL_LINK", path, why, "Shell Link header size and class identifier")
                    self.gap("SHELL_LINK_TARGET", path, "Shell Link target fields were not decoded.")
                if kind in {"pe", "media", "unknown", "game asset"} and data is not None:
                    self.embedded_zip(item, data, depth)
                if kind in {"media", "unknown"} and data is not None:
                    self.binary_links(item, data, kind + " string")
                elif kind == "windows shortcut":
                    self.binary_links(item, head, "shortcut header string")
                if kind == "zip":
                    if data is None or depth >= MAX_NESTED:
                        self.gap("NESTED_LIMIT", path, "Nested ZIP exceeds buffer or recursion limit.")
                    else:
                        item["zip_structure"] = self.inspect_archive(io.BytesIO(data), path + "!/", depth + 1)
                        item["coverage"].append("nested ZIP entries scanned")
                elif kind in {"gzip", "tar"}:
                    self.wrapped(item, data, kind, depth)
                elif kind == "pe" and data is not None:
                    self.binary(item, bytes(data))
                elif kind == "text" and data is not None:
                    self.text(item, bytes(data), suffix, relative, manifests)
                elif kind == "unreal toc" and data is not None:
                    metadata, members = iostore_index(data)
                    item["iostore"] = metadata
                    if members is None:
                        self.gap("IOSTORE_INDEX", path, "The IoStore directory is unavailable or encrypted.")
                    else:
                        item["iostore_directory"] = members
                        if metadata["unlisted_chunk_types"] not in ({}, {"6": 1}):
                            self.gap("IOSTORE_UNLISTED", path, "Unmapped IoStore chunks outside the expected container header.", metadata["unlisted_chunk_types"])
                        item["coverage"].append("IoStore header and directory names")
                        for member in members:
                            name = member["path"]
                            if PurePosixPath(name).suffix.lower() in PAYLOAD:
                                self.flag("review", "UE_EXECUTABLE_NAME", path, "IoStore index contains an executable or script filename. Review the asset type.", name)
                    tocs.append((normalized, item))
                elif kind == "unreal pak":
                    item["pak"] = pak_footer(tail, total, data)
                    item["coverage"].append("Pak footer; mount and index count where readable")
                    members = item["pak"].get("directory", [])
                    if "directory" in item["pak"]:
                        item["coverage"].append("Pak directory names")
                    self.scan_pak_members(item, data, members, depth)
                    covered = sum("sha256" in member for member in members)
                    if item["pak"].get("index_entries", -1) != covered:
                        self.gap("PAK_CONTENT", path, "Some Pak entries were unavailable, compressed, encrypted, or outside the supported parser limits.",
                                 {"listed": len(members), "payloads_read": covered, "declared": item["pak"].get("index_entries")})
                elif kind == "unreal data":
                    item["coverage"].append("raw IoStore payload hashed")
                elif kind == "game asset":
                    if data is not None:
                        self.binary_links(item, data, "asset string")
                        if suffix in (".uasset",".umap",".uexp"):
                            self.blueprint_refs(item, data)
                    item["coverage"].append("game object and Blueprint semantics not interpreted")
                elif kind == "media":
                    item["coverage"].append("media signature only; media body not decoded")
                elif kind == "unknown":
                    self.gap("UNKNOWN_FORMAT", path, "File type was not recognized after hashing.")
                elif kind != "windows shortcut":
                    self.gap("UNSUPPORTED_CONTENT", path, "Content parser unavailable, or the member exceeds the parser buffer limit.", kind)
            except (ValueError, IndexError, UnicodeError, NotImplementedError, OSError, RuntimeError, EOFError, zipfile.BadZipFile, struct.error, zlib.error, tarfile.TarError) as exc:
                self.gap("READ_OR_PARSE_ERROR", path, "File could not be completely inspected.", str(exc))
        for relative, manifest in manifests:
            parent = PurePosixPath(relative).parent
            for name, binary in manifest.items():
                candidate = str(parent / str(binary)).casefold()
                if not isinstance(binary, str) or "/" in binary or "\\" in binary or ":" in binary or candidate not in local:
                    self.flag("review", "MODULE_TARGET", prefix + relative, "A module target is missing or is not a file beside its manifest.", f"{name} -> {binary!s}")
                else:
                    local[candidate].setdefault("module_bindings", []).append({"module": name, "manifest": prefix + relative})
        for relative, item in tocs:
            candidate = relative[:-5] + ".ucas"
            if candidate in readable and "iostore_directory" in item and item["iostore"]["partitions"] == 1:
                payload = local[candidate]
                try:
                    toc = archive.read(readable[relative])
                    progress = getattr(self.pool,"asset_progress",None)
                    with archive.open(readable[candidate]) as stream_data:
                        for name, raw in chunks(toc, item["iostore"], item["iostore_directory"], stream_data,
                                                payload["bytes"], lambda:self.dead_budget, self.decoder):
                            if progress:
                                progress(payload["path"],len(item.get("decoded_assets",[]))+1,item["iostore"]["chunks"])
                            self.dead_budget -= len(raw)
                            detail = {"path":name}
                            item.setdefault("decoded_assets", []).append(detail)
                            self.asset(payload, detail, raw, depth, "IoStore")
                            del raw
                    payload["decoded"] = True
                    self.unreal["iostore_complete"] += 1
                except (ValueError, IndexError, OSError, RuntimeError, EOFError, zipfile.BadZipFile, struct.error, zlib.error) as exc:
                    payload["decoder_error"] = str(exc)
                finally:
                    if getattr(self.pool,"asset_progress",None):
                        self.pool.asset_progress("",0,0)
            stem = relative[:-5]
            for n in range(min(item["iostore"]["partitions"], 64)):
                candidate = stem + (f"_s{n}" if n else "") + ".ucas"
                if candidate not in local:
                    self.flag("review", "MISSING_IOSTORE_PART", item["path"], "An IoStore data partition referenced by the TOC is missing.", candidate)
                    self.gap("MISSING_IOSTORE_PART", item["path"], "Missing IoStore partition.", candidate)

        for entry_item in local.values():
            if entry_item.get("type") == "unreal data" and not entry_item.get("decoded"):
                self.gap("IOSTORE_PAYLOAD", entry_item["path"], "IoStore decoding incomplete.",
                         entry_item.get("decoder_error","No matching readable single-part TOC."))

    def wrapped(self, item, data, kind, depth):
        """Use an in-memory stored ZIP adapter so inner paths use the same rules and budgets."""
        path = item["path"]
        if data is None or depth >= MAX_NESTED:
            self.gap("NESTED_LIMIT", path, "Nested container exceeds the parser or recursion limit.")
            return
        memory = io.BytesIO()
        with zipfile.ZipFile(memory, "w", zipfile.ZIP_STORED) as archive:
            if kind == "gzip":
                cap = min(MAX_PARSE, self.dead_budget, len(data) * MAX_RATIO)
                decoder = zlib.decompressobj(31)
                body = decoder.decompress(data, cap + 1)
                if len(body) > cap or not decoder.eof:
                    self.gap("GZIP_INCOMPLETE", path, "Gzip stream exceeds the expansion budget or is truncated.")
                    return
                if decoder.unused_data:
                    self.gap("GZIP_EXTRA", path, "Additional data after the first gzip stream.", len(decoder.unused_data))
                name = PurePosixPath(path).name
                if name.lower().endswith(".gz"):
                    name = name[:-3]
                elif name.lower().endswith(".tgz"):
                    name = name[:-4] + ".tar"
                else:
                    name = "gzip-content"
                archive.writestr(name or "gzip-content", body)
            else:
                pos = 0
                # Read one basic TAR header at a time. Never follow links, devices,
                # sparse maps or extension records, and never write member paths.
                while pos < len(data):
                    header = bytes(data[pos:pos + 512])
                    if header == bytes(512):
                        if len(data) - pos < 1024 or any(data[pos:]):
                            self.gap("TAR_END", path, "Incomplete end marker or unexpected data after TAR members.")
                        break
                    if len(archive.filelist) + self.member_count >= MAX_MEMBERS:
                        self.gap("MEMBER_LIMIT", path, "Reached the overall archive member limit.")
                        break
                    entry = tarfile.TarInfo.frombuf(header, "utf-8", "strict")
                    pos += 512
                    if entry.size < 0 or pos + entry.size > len(data):
                        raise ValueError("TAR member exceeds container bounds")
                    if entry.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and entry.name and not entry.name.endswith("/"):
                        archive.writestr(entry.name, data[pos:pos + entry.size])
                    elif entry.type != tarfile.DIRTYPE or entry.size:
                        self.gap("TAR_SPECIAL", path, "Unsupported TAR entry. Remaining records were not interpreted.", entry.name)
                        break
                    pos += (entry.size + 511) // 512 * 512
                else:
                    self.gap("TAR_END", path, "TAR end marker missing.")
        self.inspect_archive(memory, path + "!/", depth + 1)
        item["coverage"].append(kind + " regular members routed through in-memory ZIP reader")

    def scan_pak_members(self, item, data, members, depth):
        for member in members:
            name = member["path"]
            path = item["path"] + "!/" + name.lstrip("/")
            suffix = PurePosixPath(name).suffix.lower()
            if suffix in PAYLOAD:
                self.flag("review", "UE_EXECUTABLE_NAME", path, "Pak directory contains an executable or script filename.")
            length = member.get("uncompressed_bytes",0)
            if length > self.dead_budget:
                continue
            if "record_at" in member:
                self.dead_budget -= length
                try:
                    body = pak_payload(data,member["record_at"],item["pak"]["index_offset"],
                                       member["compression_index"],length,member["codec"],self.decoder)
                except (ValueError,struct.error,zlib.error) as exc:
                    member["decoder_error"] = str(exc)
                    continue
                self.unreal["pak_inflated"] += 1
            elif "offset" in member:
                self.dead_budget -= length
                start = member["offset"]
                body = bytes(data[start:start + length])
            else:
                continue
            self.asset(item, member, body, depth, "Pak")
            del body

    def asset(self, item, member, body, depth, container):
            name = member["path"]
            path = item["path"] + "!/" + name.lstrip("/")
            suffix = PurePosixPath(name).suffix.lower()
            self.unreal[container+"_entries"] += 1
            self.unreal["bytes"] += len(body)
            member["sha256"] = hashlib.sha256(body).hexdigest()
            if self.pool:
                self.pool.observe(path, member["sha256"], body)
            kind = member["type"] = file_type(body[:4096], suffix)
            detail = {"path": path, "coverage": [container+" member read and hashed"]}
            try:
                if kind == "pe":
                    if suffix not in EXEC:
                        self.flag("review", "PE_EXTENSION", path, "Windows executable signature disagrees with its filename extension.", "MZ header at byte 0")
                    self.binary(detail, body)
                elif kind == "text" and len(body) <= MAX_TEXT:
                    self.text(detail, body, suffix, name, [])
                elif kind in {"gzip", "tar"}:
                    self.wrapped(detail, body, kind, depth)
                elif kind == "zip" and depth < MAX_NESTED:
                    detail["zip_structure"] = self.inspect_archive(io.BytesIO(body), path + "!/", depth + 1)
                    detail["coverage"].append("nested ZIP entries scanned")
                else:
                    self.binary_links(detail, body, container+" member string")
                    if suffix in (".uasset",".umap",".uexp"):
                        self.blueprint_refs(detail, body)
                    self.embedded_zip(detail, body, depth)
                    if kind not in {"game asset", "media"}:
                        self.gap(container.upper()+"_MEMBER_CONTENT", path, "No complete parser for this Unreal member.", kind)
            except (ValueError, IndexError, OSError, RuntimeError, EOFError, zipfile.BadZipFile, struct.error, zlib.error, tarfile.TarError) as exc:
                self.gap(container.upper()+"_MEMBER_PARSE", path, "The decoded member was read but its format could not be fully parsed.", str(exc))
            member["archive_name"] = name
            member.update(detail)

    def blueprint_refs(self, item, body):
        # Name-table evidence only. These symbols may be unused imports.
        signals = {}
        for category, names in (("network",("HttpRequest","ProcessRequest","DownloadImage","DownloadFile","VaRestRequestJSON")),
                                ("launch",("CreateProc","ShellExecute","ExecuteProcess","LaunchURL","LoadLibrary")),
                                ("deferred",("K2_SetTimer","SetTimerByFunctionName","ReceiveTick","ReceiveBeginPlay"))):
            for name in names:
                if name.encode() in body or name.encode("utf-16-le") in body:
                    signals.setdefault(category,[]).append(name)
        if signals:
            self.unreal["assets_with_behavior_names"] += 1
            item["blueprint_names"] = signals
            if "network" in signals and "launch" in signals:
                self.flag("review","ASSET_BEHAVIOR_NAMES",item["path"],
                          "Unreal asset references network and launch functions. Names alone do not establish execution or call order.",signals)

    def embedded_zip(self, item, data, depth):
        # Only report after the complete ZIP directory passes the usual preflight.
        if b"PK\x05\x06" not in data[-65557:]:
            return
        candidate = io.BytesIO(data)
        try:
            shape = directory_preflight(candidate)
        except zipfile.BadZipFile:
            return
        path = item["path"]
        self.flag("review", "EMBEDDED_ZIP", path, "A valid ZIP directory was found inside a file recognized as another format.", shape)
        if depth >= MAX_NESTED:
            self.gap("NESTED_LIMIT", path, "Embedded ZIP was identified but exceeded the recursion limit.")
            return
        item["embedded_zip"] = self.inspect_archive(candidate, path + "!embedded/", depth + 1, embedded=True)

    def binary_links(self, item, data, context, base=0, cutoff=None):
        path = item["path"]
        coverage = "ASCII and UTF-16LE URL string search"
        if coverage not in item["coverage"]:
            item["coverage"].append(coverage)
        links = {row["string"]: row for row in item.get("url_strings", [])}
        previously_seen = set(links)
        for pattern, coding, delimiter in ((URL_ASCII, "ascii", b"://"),
                                           (URL_WIDE, "utf-16-le", b":\0/\0/\0")):
            if delimiter not in data:
                continue
            for match in pattern.finditer(data):
                if cutoff is not None and match.start() >= cutoff:
                    break
                value = match[0].decode(coding)
                at = hex(base + match.start())
                if not self.add_url(path, value, offset=at, encoding=coding, context=context):
                    break
                links.setdefault(value, {"offset": at, "string": value, "encoding": coding})
        item["url_strings"] = list(links.values())
        for value, evidence in links.items():
            if value not in previously_seen and NUMBER_AT_END.search(value):
                rule = "PE_EXECUTABLE_URL" if context == "PE string" else "ASSET_EXECUTABLE_URL"
                self.flag("review", rule, path, "Embedded URL names an executable or script. A string does not prove the URL is used.", evidence)

    def binary(self, item, data):
        path = item["path"]
        self.binary_links(item, data, "PE string")
        slots = {}
        header, imports = pe_imports(data, slots)
        item["pe"] = header
        item["imports"] = [
            {"module": module, "symbol": symbol, "offset": hex(at), "delay_load": delayed}
            for module, symbol, at, delayed in imports
        ]
        item["coverage"].append("PE import and delay-import tables")
        download = []
        process = []
        injection = []
        networking = []
        dynamic = []
        for row in item["imports"]:
            module, symbol = row["module"], row["symbol"]
            if module == "module" and IMPORT_NETWORK.search(symbol):
                networking.append(row)
            elif IMPORT_DOWNLOAD.search(symbol):
                download.append(row)
            elif IMPORT_PROCESS.search(symbol):
                process.append(row)
            elif IMPORT_INJECT.search(symbol):
                injection.append(row)
            elif IMPORT_DYNAMIC.search(symbol):
                dynamic.append(row)
        if download and process:
            self.flag("review", "PE_DOWNLOAD_AND_PROCESS", path, "The same binary imports download and process-launch functions. Static imports do not establish a call chain.", download + process)
        else:
            if download or networking:
                self.flag("info", "PE_NETWORK_IMPORTS", path, "The binary imports networking functions or a networking library.", download + networking)
            if process:
                self.flag("info", "PE_PROCESS_IMPORTS", path, "The binary imports process-launch functions.", process)
        if len({row["symbol"] for row in injection}) > 1:
            self.flag("review", "PE_REMOTE_PROCESS_IMPORTS", path, "Multiple imported APIs operate on another process's memory or threads.", injection)
        if dynamic:
            item["dynamic_loader_imports"] = dynamic
        try:
            code = inspect_code(data, slots)
        except (ImportError, ValueError, RuntimeError, struct.error, OverflowError) as exc:
            self.gap("NATIVE_CODE", path, "Native instruction check incomplete.", str(exc))
            return
        item["native_code"] = code
        item["coverage"].append("x64 executable sections decoded for import calls and jump references")
        item["coverage"].append("Win64 static control flow and ordered import paths")
        flow = code["behavior"]
        if flow["ordered_paths"]:
            self.flag("review", "MOD_NATIVE_PATH", path,
                      "A possible control path reaches a network request or transfer and then a process launch or library load. Check the arguments. The path does not establish a shared payload or actual execution.",
                      flow["ordered_paths"])
        if flow["limited"]:
            self.gap("NATIVE_PATH_LIMIT", path, "Ordered path search reached its work or example limit.",
                     flow["states"])
        unknowns = {k: flow[k] for k in ("unresolved_control_sites", "unmapped_targets", "unplaced_tagged_sites") if flow[k]}
        if unknowns:
            self.gap("NATIVE_FLOW", path, "Some control transfers or labelled sites could not be followed statically.",
                     unknowns)
        if code["invalid_instructions"]:
            self.gap("NATIVE_DECODE", path, "Some executable-section bytes did not decode as x64 instructions.",
                     code["invalid_instructions"])
        if code["review_groups"]:
            self.flag("review", "MOD_NATIVE_CALL_GROUP", path,
                      "A compiled function region contains calls for external transfer and process launch or library loading. Check its purpose and inputs. Call sites alone do not prove data flow.",
                      code["review_groups"])

    def text(self, item, data, suffix, relative, manifests):
        path = item["path"]
        encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        if encoding != "utf-16" and b"\0" in data:
            raise ValueError("binary bytes in member identified as text")
        decoded = data.decode(encoding)
        item["coverage"].append("all decoded text lines scanned")
        lines = decoded.splitlines()
        item["lines"] = len(lines)
        is_source = suffix in SCRIPT or decoded.startswith("#!")
        is_powershell = suffix in {".ps1", ".psm1"}
        for line_no, line in enumerate(lines, 1):
            context = "standalone quoted string" if is_powershell and QUOTED_LINE.fullmatch(line) else "script/source" if is_source else "document or metadata"
            for match in URL_TEXT.finditer(line):
                value = match[0].rstrip(".,;")
                if not self.add_url(path, value, line=line_no, column=match.start() + 1, encoding=encoding, context=context):
                    break
            if path in self.link_budget_reached:
                break
        if suffix in {".modules", ".uplugin", ".uproject"}:
            metadata = json.loads(decoded)
            if not isinstance(metadata, dict):
                raise ValueError("manifest root is not a JSON object")
            modules = metadata.get("Modules", {})
            if suffix == ".modules" and isinstance(modules, dict):
                manifests.append((relative, modules))
            item["manifest"] = {name: metadata[name] for name in ("FriendlyName", "CreatedBy", "Version", "VersionName", "SemVersion", "GameVersion", "GameFeature", "BuildId", "Modules", "Plugins") if name in metadata}
            item["coverage"].append("JSON manifest parsed")
        if not is_source:
            return
        if suffix in CPP:
            rows=cues(decoded)
            item["source_cues"]=dict(Counter(r["category"] for r in rows))
            if review(rows):
                self.flag("review","SOURCE_CALLS",path,
                          "Source includes remote process access or both request and launch/load operations. Check the arguments and call paths.",
                          [r for r in rows if r["category"] not in ("timer","registration")][:32])
        net = []
        proc = []
        quoted = []
        writes = {}
        correlated = []
        for line_no, line in enumerate(lines, 1):
            if line.lstrip().startswith(("#", "//", "/*", "*", "::", "--", "REM ", "rem ")):
                continue
            is_quoted = is_powershell and QUOTED_LINE.fullmatch(line)
            for match, into in ((NETWORK.search(line), net), (PROCESS.search(line), proc)):
                if match:
                    start = max(0, match.start() - 80)
                    evidence = {"line": line_no, "column": match.start() + 1, "match": match[0], "excerpt": line[start:start + 240]}
                    destination = quoted if is_quoted else into
                    if len(destination) <= MAX_SCRIPT_MARKERS:
                        destination.append(evidence)
            if is_powershell and not is_quoted:
                download = PS_DOWNLOAD.match(line)
                if download and URL_TEXT.search(line):
                    literal = simple_path(download["path"])
                    if literal:
                        writes[literal] = line_no
                launch = PS_LAUNCH.match(line)
                if launch:
                    literal = simple_path(launch["path"])
                    if literal in writes and len(correlated) < 100:
                        correlated.append({"literal_path": literal, "download_line": writes[literal], "launch_line": line_no})
        if any(len(rows) > MAX_SCRIPT_MARKERS for rows in (net, proc, quoted)):
            self.gap("SCRIPT_EVIDENCE_LIMIT", path, "Some script evidence was omitted after the retention limit.")
            net = net[:MAX_SCRIPT_MARKERS]
            proc = proc[:MAX_SCRIPT_MARKERS]
            quoted = quoted[:MAX_SCRIPT_MARKERS]
        if quoted:
            self.flag("info", "TEXT_QUOTED_MARKERS", path, "Download or launch words occur in standalone quoted strings. This is lexical evidence only.", quoted)
        if correlated:
            self.flag("review", "TEXT_DOWNLOAD_TARGET_LAUNCHED", path, "PowerShell download and later process commands name the same literal file path. Branch conditions and runtime execution were not checked.", correlated)
        def nearby(evidence, other):
            positions = [row["line"] for row in other]
            result = []
            for row in evidence:
                lower = bisect_left(positions, row["line"] - 12)
                if lower < len(positions) and positions[lower] <= row["line"] + 12:
                    result.append(row)
            return result

        near = nearby(proc, net)
        if near:
            relevant_net = nearby(net, near)
            self.flag("review", "TEXT_DOWNLOAD_AND_PROCESS", path, "Network and process-launch expressions appear within 12 lines. The scanner does not establish control or data flow.", sorted(relevant_net + near, key=lambda row: row["line"]))
        if net and not near:
            self.flag("info", "TEXT_NETWORK", path, "Possible network calls in script or source.", net)
        if proc and not near:
            self.flag("info", "TEXT_PROCESS", path, "Possible process execution in script or source.", proc)

    def run(self):
        shape = None
        with self.source.open("rb") as fp:
            package_hash = hashlib.sha256()
            secondary = (hashlib.md5(), hashlib.sha1()) if self.pool and self.pool.feeds else ()
            for block in iter(lambda: fp.read(BLOCK), b""):
                package_hash.update(block)
                for h in secondary:
                    h.update(block)
            if self.pool:
                self.pool.observe("ZIP", package_hash.hexdigest(), None, tuple(h.hexdigest() for h in secondary), True)
            fp.seek(0)
            try:
                shape = self.inspect_archive(fp)
            except (zipfile.BadZipFile, OSError, ValueError) as exc:
                self.gap("OPEN_ARCHIVE", str(self.source), "The input could not be read as a ZIP.", str(exc))
        members_by_path = {member["path"]: member for member in self.inventory}
        for link in self.links:
            bindings = members_by_path.get(link["path"], {}).get("module_bindings")
            if bindings:
                link["module_bindings"] = bindings
        return {
            "file": self.source.as_posix(), "sha256": package_hash.hexdigest(),
            "bytes": self.source.stat().st_size,
            "summary": dict(Counter(item.get("type", "skipped") for item in self.inventory)),
            "hashed_members": sum("sha256" in item for item in self.inventory),
            "member_count": len(self.inventory), "findings": self.findings,
            "unreal": dict(self.unreal), "coverage_gaps": self.gaps, "members": self.inventory, "links": self.links, "zip_structure": shape,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zips", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--baseline", type=Path, help="Compare each input ZIP against a known previous release.")
    args = parser.parse_args()
    inputs = ([args.baseline] if args.baseline else []) + args.zips
    if any(p.resolve() == args.output.resolve() for p in inputs):
        parser.error("report path must differ from all input paths")
    if not 1 <= args.workers <= 4:
        parser.error("--workers must be between 1 and 4")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        reports = list(pool.map(lambda path: Scan(path).run(), inputs))
    baseline = reports.pop(0) if args.baseline else None
    if baseline:
        if any(gap["rule"] == "OPEN_ARCHIVE" for gap in baseline["coverage_gaps"]):
            parser.error("baseline could not be read as a ZIP")
        for report in reports:
            if not any(gap["rule"] == "OPEN_ARCHIVE" for gap in report["coverage_gaps"]):
                report["comparison"] = release_delta(baseline, report)
    dest = args.output
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8") as fp:
        json.dump({"schema_version": 1, "scanner": "mod-zip-scanner", "archives": reports}, fp, ensure_ascii=True, indent=2)
        fp.write("\n")
    for report in reports:
        print(f"{report['file']} | {report['hashed_members']}/{report['member_count']} members hashed | "
              f"{len(report['findings'])} findings | {len(report['coverage_gaps'])} coverage gaps", flush=True)
        if "comparison" in report:
            delta = report["comparison"]
            print(f"  vs baseline: {delta['members_by_status']} | {len(delta['new_urls'])} new URLs | "
                  f"{len(delta['new_findings'])} new findings", flush=True)
    return 2 if any(any(gap["rule"] == "OPEN_ARCHIVE" for gap in report["coverage_gaps"]) for report in reports) else 0


if __name__ == "__main__":
    sys.exit(main())

