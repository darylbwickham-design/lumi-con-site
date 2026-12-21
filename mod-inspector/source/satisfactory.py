"""Satisfactory package structure and declared target consistency. No game execution."""
from pathlib import PurePosixPath
import re

TARGETS = {"Windows", "WindowsServer", "LinuxServer"}
FLAT = "Single target"
VERSION = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?")


def string(value):
    return value.strip()[:256] if isinstance(value, str) else ""


def inspect_mod(report):
    issues = []
    targets = []
    identities = set()
    members = [m for m in report["members"] if "!/" not in m["path"] and "!embedded/" not in m["path"]]
    descriptors = [m for m in members if m["path"].lower().endswith(".uplugin")]

    def issue(code, path, why):
        issues.append({"rule": code, "level": "review", "path": path, "why": why})

    for item in descriptors:
        path = item["path"]
        parts = path.split("/")
        if len(parts) == 1:
            target = FLAT
        elif len(parts) == 2 and parts[0] in TARGETS:
            target = parts[0]
        else:
            issue("MOD_LAYOUT", path, "Place the descriptor at the root of a single-target download or directly inside its platform folder.")
            continue
        if any(t["platform"] == target for t in targets):
            issue("MOD_DUPLICATE", path, "More than one mod descriptor for the same target.")
            continue
        meta = item.get("manifest")
        if not isinstance(meta, dict):
            issue("MOD_DESCRIPTOR", path, "The mod descriptor could not be read.")
            continue
        ref = parts[-1][:-8]
        version = string(meta.get("SemVersion"))
        game = string(meta.get("GameVersion"))
        if not re.fullmatch(r"[A-Za-z0-9_]+", ref):
            issue("MOD_REFERENCE", path, "Check the mod reference in the descriptor filename.")
        if not VERSION.fullmatch(version):
            issue("MOD_VERSION", path, "Expected SemVersion with major, minor and patch numbers.")
        if not game:
            issue("MOD_GAME_VERSION", path, "Missing the Satisfactory build range in GameVersion.")
        dependencies = []
        modules = set()
        for field in ("Plugins", "Modules"):
            entries = meta.get(field, [])
            if not isinstance(entries, list):
                issue("MOD_DESCRIPTOR", path, field + " must be an array.")
                continue
            for entry in entries:
                if not isinstance(entry, dict) or not string(entry.get("Name")):
                    issue("MOD_DESCRIPTOR", path, "An entry in " + field + " has no name.")
                    continue
                name = string(entry["Name"])
                if field == "Modules":
                    if entry.get("Type") in ("Runtime", "RuntimeNoCommandlet", "ClientOnly", "ServerOnly", None):
                        if entry.get("Type") == "ClientOnly" and target.endswith("Server"):
                            continue
                        if entry.get("Type") == "ServerOnly" and target == "Windows":
                            continue
                        if entry.get("PlatformAllowList") and isinstance(entry["PlatformAllowList"], list):
                            if target != FLAT and ("Linux" if target == "LinuxServer" else "Win64") not in entry["PlatformAllowList"]:
                                continue
                        modules.add(name)
                elif entry.get("Enabled", True) and not entry.get("BasePlugin"):
                    requirement = string(entry.get("SemVersion"))
                    dependencies.append({"name": name, "range": requirement, "optional": bool(entry.get("Optional"))})
                    if name == "SML" and not requirement:
                        issue("SML_RANGE", path, "SML is listed without a version requirement.")
                    if name == ref:
                        issue("MOD_SELF_DEPENDENCY", path, "The mod lists itself as a dependency.")
        prefix = "" if target == FLAT else target + "/"
        local = [m for m in members if m["path"].startswith(prefix)]
        stores = set()
        bound = set()
        for m in local:
            full = m["path"]
            leaf = PurePosixPath(full).name
            if leaf.lower().endswith(".modules"):
                mapping = m.get("manifest", {}).get("Modules")
                if not isinstance(mapping, dict):
                    issue("MOD_BINDINGS", full, "Missing or malformed module name to binary mapping.")
                elif leaf.startswith("Factory"):
                    for name in modules - mapping.keys():
                        issue("MOD_TARGET_BINDING", full, "No binary mapping for declared module " + name + ".")
            if not leaf.lower().endswith((".dll", ".so")):
                continue
            bindings = m.get("module_bindings", [])
            if leaf.startswith("FactoryGame") and not bindings:
                issue("MOD_UNBOUND_BINARY", full, "A FactoryGame binary has no matching entry in the adjacent .modules file.")
            for binding in bindings:
                name = binding["module"]
                bound.add(name)
                manifest = PurePosixPath(binding["manifest"]).name
                if name not in modules:
                    issue("MOD_UNDECLARED_BINARY", full, "Module binding for " + name + " has no corresponding runtime declaration.")
                if m.get("type") not in ("pe", "elf"):
                    issue("MOD_BINARY_TYPE", full, "The bound binary does not have a supported native module header.")
                for marker, label in (("FactoryGameSteam-", "Steam"), ("FactoryGameEGS-", "Epic Games")):
                    if manifest.startswith(marker):
                        if leaf.startswith(marker):
                            stores.add(label)
                        else:
                            issue("MOD_STORE_MISMATCH", full, "The binary name disagrees with the " + label + " module manifest.")
        for name in sorted(modules - bound):
            issue("MOD_RUNTIME_MISSING", path, "No packaged binary binding found for " + name + " on " + target + ".")
        identities.add((ref, version, game))
        targets.append({"platform": target, "reference": ref, "version": version, "game": game,
                        "title": string(meta.get("FriendlyName")) or ref, "author": string(meta.get("CreatedBy")),
                        "game_feature": meta.get("GameFeature") is True, "dependencies": dependencies,
                        "modules": sorted(modules), "store_bindings": sorted(stores),
                        "paks": sum(m.get("type") == "unreal pak" for m in local),
                        "iostore": sum(m.get("type") == "unreal toc" for m in local)})
    if not descriptors:
        issue("MOD_MISSING", "Package", "No .uplugin descriptor. Choose a Satisfactory release ZIP or SMOD.")
    if len(identities) > 1:
        issue("MOD_IDENTITY", "Package", "Platform descriptors disagree on the mod reference, release version or game build range.")
    platforms = {t["platform"] for t in targets}
    if FLAT in platforms and len(platforms) > 1:
        issue("MOD_MIXED_LAYOUT", "Package", "The archive mixes flat and multi-target layouts.")
    elif platforms and FLAT not in platforms:
        for m in members:
            if m["path"].split("/", 1)[0] not in platforms:
                issue("MOD_OUTSIDE_TARGET", m["path"], "This file is outside every declared platform folder.")
    return {"targets": targets, "issues": issues}
