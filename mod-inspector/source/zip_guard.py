"""Bound ZIP metadata before constructing a ZipFile. No extraction takes place."""
import re
import struct
import unicodedata
import zipfile

MAX_DIRECTORY = 32 * 1024 * 1024
MEMBER_LIMIT = 50_000
STORED_AND_DEFLATE = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])", re.I)


def windows_path(name):
    name = unicodedata.normalize("NFC", name.replace("\\", "/"))
    parts = name.rstrip("/").split("/")
    issues = []
    if name.startswith("/") or any(part in ("", ".", "..") for part in parts):
        issues.append("absolute, empty or relative path segment")
    for part in parts:
        if re.search(r'[<>:"|?*\x00-\x1f]', part):
            issues.append("Windows-invalid character or alternate data stream")
        if part != part.rstrip(" ."):
            issues.append("Windows strips trailing dots or spaces")
        if RESERVED.fullmatch(part.split(".", 1)[0].rstrip(" ")):
            issues.append("Windows reserved device name")
        if any(unicodedata.bidirectional(c) in {"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"} for c in part):
            issues.append("directional control character can disguise the displayed path")
    key = "/".join(part.rstrip(" .").casefold() for part in parts)
    return key, list(dict.fromkeys(issues))


def directory_preflight(stream):
    """Returns the declared directory size, count and ZIP64 status after validation."""
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(max(0, size - 65557))
    tail = stream.read(65557)
    start = tail.rfind(b"PK\x05\x06")
    while start >= 0:
        if start + 22 <= len(tail):
            comment_size, = struct.unpack_from("<H", tail, start + 20)
            if start + 22 + comment_size == len(tail):
                break
        start = tail.rfind(b"PK\x05\x06", 0, start)
    if start < 0:
        raise zipfile.BadZipFile("missing ZIP end record or unexpected trailing bytes")
    disk, directory_disk, disk_count, count, length, offset, _ = struct.unpack_from("<4H2IH", tail, start + 4)
    end = size - len(tail) + start
    has_locator = start >= 20 and tail[start - 20:start - 16] == b"PK\x06\x07"
    if has_locator:
        locator = end - 20
        zip64_disk, zip64_at, disks = struct.unpack_from("<IQI", tail, start - 16)
        if disks != 1 or zip64_disk or zip64_at + 56 != locator:
            raise zipfile.BadZipFile("unsupported multi-disk or extended ZIP64 end record")
        stream.seek(zip64_at)
        z64 = stream.read(56)
        if len(z64) != 56 or z64[:4] != b"PK\x06\x06":
            raise zipfile.BadZipFile("invalid ZIP64 end record")
        record_length, _, _, disk, directory_disk, disk_count, count, length, offset = struct.unpack_from("<QHHIIQQQQ", z64, 4)
        if record_length != 44:
            raise zipfile.BadZipFile("unsupported ZIP64 record length")
        end = zip64_at
    elif count == 0xffff or length == 0xffffffff or offset == 0xffffffff:
        raise zipfile.BadZipFile("ZIP64 end record is missing")
    if disk or directory_disk or disk_count != count:
        raise zipfile.BadZipFile("multi-disk ZIPs are not supported")
    if length > MAX_DIRECTORY or count > MEMBER_LIMIT or count * 46 > length:
        raise zipfile.BadZipFile("ZIP central directory exceeds size/count limits or has inconsistent bounds")
    directory_at = end - length
    if not 0 <= offset <= directory_at <= end <= size:
        raise zipfile.BadZipFile("invalid ZIP directory bounds")
    stream.seek(directory_at)
    for _ in range(count):
        header = stream.read(46)
        if len(header) != 46 or header[:4] != b"PK\x01\x02":
            raise zipfile.BadZipFile("unexpected or truncated ZIP directory record")
        name, extra, comment = struct.unpack_from("<3H", header, 28)
        if stream.tell() + name + extra + comment > end:
            raise zipfile.BadZipFile("ZIP directory record extends beyond its declared bounds")
        stream.seek(name + extra + comment, 1)
    if stream.tell() != end:
        raise zipfile.BadZipFile("ZIP central directory count or size disagrees with its records")
    stream.seek(0)
    return {"directory_bytes": length, "declared_members": count, "zip64": has_locator,
            "prefix_bytes": directory_at - offset}


def local_header_matches(stream, entry):
    """Check load-relevant fields before the standard library opens the member."""
    saved = stream.tell()
    try:
        stream.seek(entry.header_offset)
        raw = stream.read(30)
        if len(raw) != 30 or raw[:4] != b"PK\x03\x04":
            return False
        flags, method, _, _, crc, stored, size, name_length, extra_length = struct.unpack_from("<4H3I2H", raw, 6)
        if flags != entry.flag_bits or method != entry.compress_type:
            return False
        # With a data descriptor the central directory supplies the final values.
        if flags & 8:
            return True
        if crc != entry.CRC:
            return False
        if size == 0xffffffff or stored == 0xffffffff:
            stream.seek(name_length, 1)
            extras = stream.read(extra_length)
            position = 0
            while position + 4 <= len(extras):
                tag, length = struct.unpack_from("<HH", extras, position)
                position += 4
                if position + length > len(extras):
                    return False
                if tag == 1:
                    cursor = position
                    if size == 0xffffffff:
                        if cursor + 8 > position + length:
                            return False
                        size, = struct.unpack_from("<Q", extras, cursor)
                        cursor += 8
                    if stored == 0xffffffff:
                        if cursor + 8 > position + length:
                            return False
                        stored, = struct.unpack_from("<Q", extras, cursor)
                    break
                position += length
        return size == entry.file_size and stored == entry.compress_size
    finally:
        stream.seek(saved)

