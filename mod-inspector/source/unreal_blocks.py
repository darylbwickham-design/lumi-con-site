"""Read bounded, plain Unreal 5 compression blocks. Never load a codec from the mod."""
import struct
import zlib

MAX_BLOCK = 4 << 20
MAX_ASSET = 384 << 20


def inflate(codec, payload, expected, decoder=None):
    if not 0 < expected <= MAX_BLOCK or not 0 < len(payload) <= MAX_BLOCK:
        raise ValueError("block outside decoder limits")
    codec = codec.lower()
    if codec == "none":
        out = payload
    elif codec in ("zlib", "gzip"):
        obj = zlib.decompressobj(31 if codec == "gzip" else 15)
        out = obj.decompress(payload, expected + 1)
        if not obj.eof or obj.unused_data or obj.unconsumed_tail:
            raise ValueError("incomplete or oversized deflate stream")
    elif codec == "oodle" and decoder:
        try:
            out = decoder(payload, expected)
        except Exception as exc:
            raise ValueError("Oodle block failed validation") from exc
    else:
        raise ValueError("unsupported Unreal compression method " + codec[:32])
    if len(out) != expected:
        raise ValueError("decoded block length mismatch")
    return out


def pak_payload(data, start, limit, method, length, codec, decoder):
    if start + 57 > limit or not 0 < length <= MAX_ASSET:
        raise ValueError("invalid Pak entry extent")
    _, stored, original, index, count = struct.unpack_from("<QQQI20xI", data, start)
    if index != method or original != length or not 1 <= count <= 65536:
        raise ValueError("Pak index disagrees with compressed record")
    flags, size = struct.unpack_from("<BI", data, start + 52 + count * 16)
    if flags or not 0 < size <= MAX_BLOCK or (length + size - 1) // size != count:
        raise ValueError("unsupported Pak block size or flags")
    pos = 57 + count * 16
    if start + pos + stored > limit:
        raise ValueError("invalid Pak block bounds")
    out = bytearray()
    for i in range(count):
        lo, hi = struct.unpack_from("<QQ", data, start + 52 + i * 16)
        if lo != pos or hi <= lo or start + hi > limit or hi-lo > MAX_BLOCK:
            raise ValueError("invalid Pak compression range")
        out.extend(inflate(codec, data[start+lo:start+hi], min(size, length-len(out)), decoder))
        pos = hi
    if pos != 57 + count * 16 + stored:
        raise ValueError("invalid Pak compressed length")
    return out


def chunks(toc, meta, entries, reader, total, budget, decoder):
    """Stream single-part, aligned IoStore chunks in disk order, including the header."""
    h, n, count, _, _, _, size = struct.unpack_from("<7I", toc, 20)
    if meta["encrypted"] or meta["partitions"] != 1 or not 0 < size <= MAX_BLOCK or count > 250000:
        raise ValueError("unsupported IoStore layout")
    seeds, = struct.unpack_from("<I", toc, 84)
    overflow = struct.unpack_from("<I", toc, 96)[0] if toc[16] >= 5 else 0
    base = h + 22*n + (seeds+overflow)*4
    methods = ["none"] + meta["compression_methods"]
    names = {m["chunk"]:m["path"] for m in entries}
    if len(names) != len(entries):
        raise ValueError("ambiguous IoStore names")
    order = []
    for i in range(n):
        pos = h + 12*n + 10*i
        offset = int.from_bytes(toc[pos:pos+5], "big")
        length = int.from_bytes(toc[pos+5:pos+10], "big")
        if offset % size or length > MAX_ASSET or offset+length > size*count:
            raise ValueError("unsupported IoStore chunk extent")
        order.append((offset//size, length, i))
    cursor = 0
    previous = b""

    def padding(length):
        # UE block alignment can repeat up to 15 leading bytes before zero fill.
        pad = reader.read(length)
        aligned = (-len(previous)) % 16
        if len(pad)!=length or (any(pad) and (not previous or length<aligned or
                pad[:aligned] != (previous*16 if len(previous)<16 else previous)[:aligned] or any(pad[aligned:]))):
            raise ValueError("nonstandard IoStore padding")
    for start, length, idx in sorted(order):
        if start != cursor or length > budget():
            raise ValueError("unaccounted block or expansion budget reached")
        raw = bytearray()
        while len(raw) < length:
            pos = base + 12*cursor
            disk = int.from_bytes(toc[pos:pos+5], "little")
            packed = int.from_bytes(toc[pos+5:pos+8], "little")
            plain = int.from_bytes(toc[pos+8:pos+11], "little")
            method = toc[pos+11]
            skip = disk - reader.tell()
            if not 0 <= skip <= 65536 or disk+packed > total or not 0 < packed <= MAX_BLOCK:
                raise ValueError("invalid IoStore physical block")
            if plain != min(length-len(raw),size) or method >= len(methods):
                raise ValueError("invalid IoStore logical block")
            if skip:
                padding(skip)
            block = reader.read(packed)
            if len(block) != packed:
                raise ValueError("truncated IoStore block")
            previous = block
            raw.extend(inflate(methods[method], block, plain, decoder))
            cursor += 1
        yield names.get(idx, "chunk-%d.bin" % idx), raw
    if cursor != count or total-reader.tell() > 65536:
        raise ValueError("unaccounted IoStore data")
    padding(total-reader.tell())
