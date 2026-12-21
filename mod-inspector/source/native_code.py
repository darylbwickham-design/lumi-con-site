"""Offline Win64 code evidence for Satisfactory mods. Never load the target library."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, deque
import hashlib
import json
import re
import struct
import sys
from switch_tables import disassemble


MAX_CODE = 24 * 1024 * 1024
MAX_BRANCHES = 250000
DECODER = "iced-x86 1.21.0"
TAGS = (
    ("external transfer", r"^(URLDownloadTo|WinHttp(?:SendRequest|ReadData)|Internet(?:OpenUrl|ReadFile)|HttpSendRequest|curl_easy_perform|CreateRequest@FHttpModule|ProcessRequest@FHttp)"),
    ("process launch", r"^(CreateProcess|ShellExecute|WinExec|NtCreateUserProcess|CreateProc@F\w*PlatformProcess)"),
    ("library load", r"^(LoadLibrary|LdrLoadDll|GetDllHandle@F\w*PlatformProcess)"),
    ("symbol lookup", r"^(GetProcAddress|LdrGetProcedureAddress|GetDllExport@F\w*PlatformProcess)"),
    ("file read", r"^(ReadFile|LoadFileTo\w+@FFileHelper)"),
    ("file write", r"^(WriteFile|Save\w*ToFile@FFileHelper)"),
    ("game timer", r"^\w*SetTimer\w*@FTimerManager"),
    ("game registration", r"^(Register\w*@FModuleManager|Register\w*@U?F?G?Mod\w*|RegisterCompiledInInfo)"),
)


def classify(symbol):
    name = symbol.lstrip("?").split("@@", 1)[0]
    for category, pattern in TAGS:
        if re.search(pattern, name, re.I):
            return category, name[:140]
    return None, name


def decode(body, base, limit, checkpoints=()):
    # Each record carries the instruction RVA, branch kind and destination RVA.
    # 0 RIP call, 1 indirect jump, 2 direct call, 3 fork, 4 jump,
    # 5 return, 6 stop (invalid, trap etc), 7 unresolved call.
    if sys.platform == "emscripten":
        from js import decodeNative
        from pyodide.ffi import to_js
        result = json.loads(decodeNative(to_js(body), base, limit, to_js(list(checkpoints))))
        if "error" in result:
            raise ValueError(result["error"])
        return result
    try:
        from iced_x86 import Decoder, FlowControl
    except ImportError:
        raise ImportError("Install iced-x86 1.21.0 to inspect Win64 instructions") from None
    branches = []
    count = bad = indirect = 0
    pending=set(checkpoints)
    for ins in Decoder(64, body, ip=base):
        count += 1
        if pending and not ins.is_invalid:
            pending.discard(ins.ip)
        if ins.is_invalid:
            bad += 1
        flow = ins.flow_control
        if ins.is_invalid:
            record = (ins.ip, 6, 0)
        elif flow == FlowControl.NEXT:
            continue
        elif flow == FlowControl.CALL and ins.is_call_near:
            record = (ins.ip, 2, ins.near_branch_target)
        elif flow in (FlowControl.INDIRECT_CALL, FlowControl.INDIRECT_BRANCH):
            if flow == FlowControl.INDIRECT_CALL:
                indirect += 1
            if ins.is_ip_rel_memory_operand:
                record = (ins.ip, int(flow == FlowControl.INDIRECT_BRANCH), ins.ip_rel_memory_address)
            else:
                record = (ins.ip, 7 if flow == FlowControl.INDIRECT_CALL else 1, -1)
        elif flow in (FlowControl.CONDITIONAL_BRANCH, FlowControl.UNCONDITIONAL_BRANCH):
            record = (ins.ip, 3 if flow == FlowControl.CONDITIONAL_BRANCH else 4, ins.near_branch_target)
        elif flow == FlowControl.RETURN:
            record = (ins.ip, 5, 0)
        else:
            record = (ins.ip, 6, 0)
        if len(branches) >= limit:
            raise ValueError("native branch evidence budget reached")
        branches.append(record)
    return {"instructions": count, "invalid": bad, "indirect": indirect, "branches": branches, "aligned":not pending}


def function_ranges(data, optional, length, sections):
    if length < 144 or struct.unpack_from("<I", data, optional + 108)[0] <= 3:
        return [], []
    table, size = struct.unpack_from("<II", data, optional + 136)
    if not size:
        return [], []
    if size % 12 or size > 12 * 200000:
        raise ValueError("invalid or excessive x64 function table")
    for rva, pos, span in sections:
        if rva <= table and table + size <= rva + span:
            start = pos + table - rva
            begins, ends = [], []
            for a, b, _ in struct.iter_unpack("<III", data[start:start + size]):
                if b <= a or (ends and ends[-1] > a):
                    raise ValueError("ambiguous x64 function ranges")
                begins.append(a)
                ends.append(b)
            return begins, ends
    raise ValueError("x64 function table does not map to file data")


def summarize(branches, slots, ranges):
    starts, ends = ranges
    thunks = {ip: addr for ip, kind, addr in branches if kind == 1 and addr in slots}
    counts = Counter()
    samples = {}
    hits = defaultdict(dict)
    calls = direct = 0
    for ip, kind, addr in branches:
        if kind not in (0, 2):
            continue
        if kind == 2:
            addr = thunks.get(addr)
        if addr not in slots:
            continue
        calls += 1
        direct += int(kind == 0)
        module, symbol, delayed = slots[addr]
        tag, name = classify(symbol)
        if not tag:
            continue
        counts[tag] += 1
        index = bisect_right(starts, ip) - 1
        region = starts[index] if index >= 0 and ip < ends[index] else None
        site = {"category": tag, "module": module[:120], "symbol": name, "rva": hex(ip),
                "via": "import" if kind == 0 else "import thunk", "delay_load": delayed}
        if len(samples) < 48:
            samples.setdefault((tag, name), site)
        if region is not None and tag in {"external transfer", "library load", "process launch"}:
            hits[region].setdefault(tag, site)
    groups = [{"function_rva": hex(rva), "calls": list(sites.values())}
              for rva, sites in hits.items() if "external transfer" in sites and len(sites) > 1]
    return {"resolved_import_calls": calls, "direct_import_calls": direct,
            "import_jumps": len(thunks), "categories": dict(counts),
            "examples": list(samples.values()), "review_groups": groups[:12]}


def pe_roots(data, optional, size, sections, executable):
    """Read possible PE entry sites. Exports can also refer to data or forwarders."""
    def mapped(rva, n):
        for base, pos, length in sections:
            if base <= rva and rva + n <= base + length:
                return pos + rva - base
        raise ValueError("unmapped export table")

    def code(addr):
        return any(base <= addr < base + length for base, _, length in executable)

    entry, = struct.unpack_from("<I", data, optional + 16)
    if entry and not code(entry):
        raise ValueError("unmapped native entry point")
    exports = set()
    if size >= 120 and struct.unpack_from("<I", data, optional + 108)[0]:
        table, length = struct.unpack_from("<II", data, optional + 112)
        if length:
            if length < 40:
                raise ValueError("short export directory")
            count, vector = struct.unpack_from("<I4xI", data, mapped(table, 40) + 20)
            if count > 16384:
                raise ValueError("export entry budget reached")
            if count:
                start = mapped(vector, 4 * count)
                for addr, in struct.iter_unpack("<I", data[start:start + 4 * count]):
                    if addr and not table <= addr < table + length and code(addr):
                        exports.add(addr)
    return entry, sorted(exports)


def pe_tls_roots(data, optional, size, sections, executable):
    """Read the PE32+ callback array as file data. It contains VAs, not RVAs."""
    if struct.unpack_from("<I", data, optional + 108)[0] <= 9:
        return []
    if size < 192:
        raise ValueError("missing TLS directory entry")
    table, length = struct.unpack_from("<II", data, optional + 184)
    if not (table or length):
        return []
    if not table or length < 40:
        raise ValueError("truncated TLS directory")
    image, = struct.unpack_from("<Q", data, optional + 24)

    def mapped(addr, n):
        for base, pos, span in sections:
            if base <= addr and addr + n <= base + span:
                return pos + addr - base
        raise ValueError("unmapped TLS directory or callback list")

    ptr, = struct.unpack_from("<Q", data, mapped(table, length) + 24)
    if not ptr:
        return []
    callbacks = []
    for i in range(1025):
        va, = struct.unpack_from("<Q", data, mapped(ptr - image + i * 8, 8))
        if not va:
            return sorted(set(callbacks))
        addr = va - image
        if not any(base <= addr < base + span for base, _, span in executable):
            raise ValueError("TLS callback outside file-backed code")
        callbacks.append(addr)
    raise ValueError("TLS callback list exceeds budget")


def transfer_signature(pairs):
    """Bind reference data to the exact ordered addresses and instruction kinds."""
    return hashlib.sha256("\n".join(f"{hex(addr)} {kind}" for addr,kind in sorted(pairs)).encode()).hexdigest()


def trace_paths(branches, slots, ranges, executable, roots, budget=350000, switches=None, tls=()):
    """Bounded may-analysis over control transfers. No instruction emulation."""
    starts, _ = ranges
    entry, exports = roots
    events = sorted(branches)
    ips = [e[0] for e in events]
    sections = sorted((a, a + n) for a, _, n in executable)
    bases = [a for a, _ in sections]

    def boundary(ip):
        section = bisect_right(bases, ip) - 1
        if section < 0 or ip >= sections[section][1]:
            return ip
        return sections[section][1]

    def locate(ip):
        i = bisect_left(ips, ip)
        if i < len(ips) and ips[i] < boundary(ip):
            return i
        return None

    # Non-branch instructions are collapsed into the following control event.
    # Unwind ranges can split a single function. Respect control transfers
    # and section ends, not arbitrary boundaries between unwind records.
    resume = {}
    target = {}
    sites = {}
    missing = set()
    unresolved = set()
    multiple = {}
    tags = {addr: classify(sym)[0] for addr, (_, sym, _) in slots.items()}
    for i, (ip, kind, addr) in enumerate(events):
        if kind in (0, 2, 3, 7) and i + 1 < len(ips) and ips[i+1] < boundary(ip):
            resume[i] = i + 1
        if kind in (2, 3, 4):
            dest = locate(addr)
            if dest is None:
                missing.add(i)
            else:
                target[i] = dest
        if kind == 1 and switches and ip in switches:
            destinations = [locate(a) for a in switches[ip]]
            if None in destinations:
                missing.add(i)
            multiple[i] = [a for a in destinations if a is not None]
        elif kind in (0, 1, 7):
            if addr not in slots:
                unresolved.add(i)
            elif tags[addr]:
                sites[i] = tags[addr]

    def walk(roots, seen):
        queue = deque(locate(root) for root in roots)
        counts = Counter()
        while queue:
            i = queue.popleft()
            if i is None or i in seen:
                continue
            seen.add(i)
            if i in sites:
                counts[sites[i]] += 1
            if i in multiple:
                queue.extend(multiple[i])
            if i in target:
                queue.append(target[i])
            if i in resume:
                queue.append(resume[i])
        return dict(counts)

    seen = set()
    entry_tags = walk([entry] if entry else [], seen)
    entry_count = len(seen)
    tls_tags = walk(tls, seen)
    export_tags = walk(exports, seen)
    def transfer(i):
        return (events[i][0], "jump" if events[i][1] == 1 else "call")
    signature = transfer_signature(transfer(i) for i in unresolved)
    root_sites = [{"rva":hex(ips[i]), "transfer":transfer(i)[1]} for i in sorted(seen & unresolved)[:64]]
    candidates = list(starts) + [addr for _, kind, addr in events if kind == 2] + bases
    extra_seen = set(seen)
    other_tags = walk(candidates, extra_seen)
    result = {"entry_rva": hex(entry) if entry else None, "exports": len(exports),
              "tls_callbacks": [hex(ip) for ip in tls], "additional_tls_categories": tls_tags,
              "unresolved_signature":signature, "root_sites":root_sites,
              "entry_events": entry_count, "entry_categories": entry_tags,
              "additional_export_categories": export_tags, "root_events": len(seen),
              "additional_candidate_categories": other_tags,
              "unplaced_tagged_sites": len(sites.keys() - extra_seen),
              "conditional_forks": sum(events[i][1] == 3 for i in seen),
              "unresolved_on_root_paths": len(seen & unresolved),
              "unresolved_control_sites": len(unresolved), "unmapped_targets": len(missing),
              "ordered_paths": [], "limited": False, "states": 0}

    # Only investigate ordered pairs where both endpoints exist. Include possible
    # callbacks with no direct route from a PE root. A label here is an import
    # reference, never evidence of a specific argument or a successful transfer.
    sinks = {"process launch", "library load"}
    result["indirect_paths"] = []
    if not ({"external transfer","symbol lookup"} & set(sites.values())) or not (unresolved or sinks.intersection(sites.values())):
        return result

    class Exhausted(Exception):
        pass

    def charge():
        if result["states"] >= budget:
            raise Exhausted
        result["states"] += 1

    # A context is (callee entry, did the caller already see a transfer?).
    # A summary returns either the caller's own source or a source established
    # inside this callee. Reuse it only at matching call continuations.
    # Keep lookups distinct from transfers at merges and across matched returns.
    def state(source):
        return sites[source] if source is not None else None

    pending = deque()
    visited = set()
    waiters = defaultdict(list)
    returns = {}
    reported = set()

    def enqueue(ctx, i, source):
        if i is None:
            return
        key = (ctx, i, state(source))
        if key not in visited:
            charge()
            visited.add(key)
            pending.append((ctx, i, source))

    def deliver(caller, after, incoming, returned):
        charge()
        enqueue(caller, after, incoming if incoming is not None else returned)

    def details(i):
        ip, kind, addr = events[i]
        module, symbol, delayed = slots[addr]
        return {"rva": hex(ip), "category": sites[i], "symbol": symbol[:140],
                "module": module[:120], "delay_load": delayed, "tail_jump": kind == 1}

    try:
        seeds = ([entry] if entry else []) + list(tls) + exports + candidates
        for root in seeds:
            i = locate(root)
            enqueue((i, None), i, None)
        while pending:
            ctx, i, source = pending.popleft()
            ip, kind, _ = events[i]
            after = resume.get(i)
            tag = sites.get(i)
            if tag == "external transfer" or (tag == "symbol lookup" and source is None):
                source = i
            elif source is not None and i in unresolved and len(result["indirect_paths"]) < 12:
                example = {"from": details(source), "at": hex(ip),
                           "kind":"jump" if kind == 1 else "call", "both_on_pe_routes": source in seen and i in seen}
                if example not in result["indirect_paths"]:
                    result["indirect_paths"].append(example)
            elif state(source) == "external transfer" and tag in sinks and i not in reported:
                reported.add(i)
                result["ordered_paths"].append({"from": details(source), "to": details(i),
                    "both_on_pe_routes": source in seen and i in seen})
                if len(reported) >= 12:
                    raise Exhausted
            if i in multiple:
                for destination in multiple[i]:
                    enqueue(ctx, destination, source)
            elif kind == 5 or (kind == 1 and i not in unresolved):
                key = (ctx, state(source))
                if key not in returns:
                    returns[key] = source
                    for waiter in waiters[ctx]:
                        deliver(*waiter, source)
            elif kind == 2 and i in target:
                dest = target[i]
                callee = (dest, state(source))
                enqueue(callee, dest, source)
                if after is not None:
                    waiter = (ctx, after, source)
                    waiters[callee].append(waiter)
                    for flag in (None, "external transfer", "symbol lookup"):
                        if (callee, flag) in returns:
                            deliver(*waiter, returns[callee, flag])
            elif kind in (3, 4):
                enqueue(ctx, target.get(i), source)
                enqueue(ctx, after, source)
            elif kind in (0, 2, 7):
                enqueue(ctx, after, source)
    except Exhausted:
        result["limited"] = True
    return result


def inspect_code(data, slots):
    pe, = struct.unpack_from("<I", data, 60)
    machine, count, _, _, _, size, _ = struct.unpack_from("<HHIIIHH", data, pe + 4)
    optional = pe + 24
    if machine != 0x8664 or struct.unpack_from("<H", data, optional)[0] != 0x20B:
        raise ValueError("only Win64 x86-64 machine code is supported")
    if size < 112 or not 1 <= count <= 96:
        raise ValueError("invalid PE layout for instruction analysis")
    sections, executable = [], []
    total = 0
    for i in range(count):
        p = optional + size + i * 40
        length, rva, raw, pos = struct.unpack_from("<IIII", data, p + 8)
        flags, = struct.unpack_from("<I", data, p + 36)
        span = min(length or raw, raw)
        if pos + raw > len(data) or rva + span > 2**32:
            raise ValueError("invalid PE section bounds")
        sections.append((rva, pos, span))
        if flags & 0x20000000 and span:
            total += span
            executable.append((rva, pos, span))
    if not executable or total > MAX_CODE:
        raise ValueError("missing executable section or code exceeds 24 MiB")
    ordered = sorted((start, start + span) for start, _, span in sections if span)
    if any(end > nxt for (_, end), (nxt, _) in zip(ordered, ordered[1:])):
        raise ValueError("overlapping PE section ranges")
    ranges = function_ranges(data, optional, size, sections)
    roots = pe_roots(data, optional, size, sections, executable)
    tls = pe_tls_roots(data, optional, size, sections, executable)
    decoded,parts,tables = disassemble(data,executable,ranges,(roots[0],roots[1]+tls),decode,MAX_BRANCHES)
    branches=decoded["branches"]
    instructions,invalid,indirect=decoded["instructions"],decoded["invalid"],decoded["indirect"]
    summary = summarize(branches, slots, ranges)
    switches={jmp:cases for _,_,_,jmp,_,cases,_ in tables}
    summary["switch_tables"]=[{"dispatch":hex(jmp),"start":hex(lo),"bytes":hi-lo,
                               "cases":count,"destinations":len(cases)}
                              for lo,hi,_,jmp,_,cases,count in tables]
    summary["behavior"] = trace_paths(branches, slots, ranges, parts, roots, switches=switches, tls=tls)
    return {"decoder": DECODER, "code_bytes": total, "executable_sections": len(executable),
            "decoded_instructions": instructions - invalid, "invalid_instructions": invalid,
            "function_ranges": len(ranges[0]), "unresolved_indirect_calls": indirect - summary["direct_import_calls"],
            **summary}
