"""Recognize bounded MSVC x64 switch tables embedded at unwind-region ends.

The scanner still hashes, searches and applies YARA to the full file. This pass
only separates instruction bytes from image-relative table data for decoding.
"""
from bisect import bisect_left, bisect_right
import re
import struct


# cmp <index>,imm8 / ja default / image-relative dispatch. Each shape keeps
# the comparison and the load on the same index, including sign extension.
_FORMS = (
    (rb"\x41\x83\xfd", rb"\x48\x8d\x15(?P<base>.{4})\x42\x8b\x8c\xaa", rb"\x48\x03\xca\xff\xe1"),
    (rb"\x83\xfb", rb"\x48\x8d\x15(?P<base>.{4})\x8b\x8c\x9a", rb"\x48\x03\xca\xff\xe1"),
    (rb"\x83\xfa", rb"\x48\x63\xc2\x48\x8d\x0d(?P<base>.{4})\x8b\x94\x81", rb"\x48\x03\xd1\xff\xe2"),
    (rb"\x83\xf8", rb"\x48\x98\x0f\xb6\x84\x07(?P<map>.{4})\x8b\x8c\x87", rb"\x48\x03\xcf\xff\xe1"),
)
_PATTERNS = tuple(re.compile(cmp + rb"(?P<last>.)\x0f\x87(?P<default>.{4})" +
                            load + rb"(?P<table>.{4})" + tail, re.S)
                  for cmp,load,tail in _FORMS)


def image_base_load(body, base, match):
    if "base" in match.groupdict():
        return match.end("base") + base + int.from_bytes(match["base"],"little",signed=True) == 0
    # In a two-level switch the image base in RDI can be shared with a
    # preceding lookup. Require a nearby RIP-relative load of the image base.
    pos=body.rfind(b"\x48\x8d\x3d", max(0,match.start()-96),match.start())
    return pos>=0 and pos+7+base+struct.unpack_from("<i",body,pos+3)[0]==0


def discover(body,base,ranges):
    starts,ends=ranges
    if not starts:
        return []
    found=[]
    for pattern in _PATTERNS:
        for match in pattern.finditer(body):
            count=match["last"][0]+1
            if not 2<=count<=128 or not image_base_load(body,base,match):
                continue
            table=int.from_bytes(match["table"],"little")
            default=base+match.end("default")+int.from_bytes(match["default"],"little",signed=True)
            if table%4 or not base+match.end()<=table<base+len(body):
                continue
            remap=None
            if "map" in match.groupdict():
                index=int.from_bytes(match["map"],"little")
                if not table<index<=table+4*count or index+count>base+len(body):
                    continue
                remap=body[index-base:index-base+count]
                n=max(remap)+1
                if table+4*n!=index or set(remap)!=set(range(n)):
                    continue
                end=index+count
            else:
                n=count
                end=table+4*n
            j=bisect_right(starts,table)-1
            if j<0 or ends[j]!=end or end>base+len(body):
                continue
            before=body[max(0,table-base-8):table-base]
            if not (before.endswith((b"\xc3",b"\xc3\x90")) or before.startswith(b"\xe9") and before.endswith(b"\x0f\x1f\x00")):
                continue
            targets=struct.unpack_from("<%dI"%n,body,table-base)
            if not all(base+match.end()<=a<table for a in (*targets,default)):
                continue
            found.append((table,end,base+match.start(),base+match.end()-2,default,tuple(sorted(set(targets))),count))
            if len(found)>512:
                return []
    found.sort()
    if any(a[1]>b[0] for a,b in zip(found,found[1:])):
        return []
    return found


def disassemble(data,executable,ranges,roots,decode,limit):
    tables=[]
    for base,offset,length in executable:
        tables.extend(discover(data[offset:offset+length],base,ranges))
    # Confirm instruction boundaries, instruction class, and no incoming
    # reference to a table. Any inconsistency falls back to ordinary decoding.
    def decode_parts(parts,check):
        result={"instructions":0,"invalid":0,"indirect":0,"branches":[]}
        for base,pos,size in parts:
            points=sorted(x for x in check if base<=x<base+size)
            row=decode(data[pos:pos+size],base,limit-len(result["branches"]),points)
            if points and not row["aligned"]:
                return None
            for k in ("instructions","invalid","indirect"):
                result[k]+=row[k]
            result["branches"].extend(row["branches"])
        return result

    if tables:
        parts=[]
        check=set()
        for base,pos,length in executable:
            here=base
            for lo,hi,cmp,jmp,default,cases,count in tables:
                if base<=lo<base+length:
                    parts.append((here,pos+here-base,lo-here))
                    check.update((cmp,jmp,default,*cases))
                    here=hi
            if here<base+length:
                parts.append((here,pos+here-base,base+length-here))
        result=decode_parts(parts,check)
        if result:
            jumps={ip for ip,kind,dest in result["branches"] if kind==1 and dest==-1}
            incoming=sorted([roots[0],*roots[1],*ranges[0],*check,
                             *(a for _,k,a in result["branches"] if k in (2,3,4))])
            if all(jmp in jumps and bisect_left(incoming,lo)==bisect_left(incoming,hi)
                   for lo,hi,_,jmp,_,_,_ in tables):
                return result,parts,tables
    return decode_parts(executable,()),executable,[]
