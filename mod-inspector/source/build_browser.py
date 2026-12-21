"""Build a single self-contained HTML application from the pinned Pyodide distribution."""
import argparse
import base64
import json
import hashlib
from pathlib import Path
from hybrid import ENGINE_FILES


def build(runtime, dest, definitions, public=False):
    root = Path(__file__).resolve().parent
    web = root / "web"
    if json.loads((runtime / "package.json").read_text("utf-8"))["version"] != "314.0.8":
        raise ValueError("Expected Pyodide 314.0.8")
    files = [runtime / name for name in ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm",
                                         "python_stdlib.zip", "pyodide-lock.json")]
    files.extend(root / name for name in ENGINE_FILES)
    yr = runtime.parent / "@virustotal" / "yara-x"
    if json.loads((yr / "package.json").read_text("utf-8"))["version"] != "1.25.0":
        raise ValueError("Expected @virustotal/yara-x 1.25.0")
    files.extend([web / "reader.py", web / "worker.js", web / "yara_browser.py",root / "references.json",
                  yr / "pkg/yara_x_js.js",yr / "pkg/yara_x_js_bg.wasm", root / "yara-x-LICENSE.txt",
                  root / "hash-LICENSE.txt", definitions / "manifest.json"])
    manifest=json.loads((definitions / "manifest.json").read_bytes())
    for name in ("hash-iocs.txt","forge-full.zip"):
        meta,=[m for m in manifest["sources"] if m["file"]==name]
        path=definitions/name
        if not meta["entries"] or hashlib.sha256(path.read_bytes()).hexdigest()!=meta["sha256"]:
            raise ValueError("Invalid definition snapshot for "+name)
        files.append(path)
    resources = {p.name: base64.b64encode(p.read_bytes()).decode("ascii") for p in files}
    if public:
        resources["references.json"]=base64.b64encode(b'{"schema":1,"profiles":{}}').decode("ascii")
    ooz = runtime.parent / "ooz-wasm"
    if json.loads((ooz/"package.json").read_text("utf-8"))["version"] != "2.0.0":
        raise ValueError("Expected ooz-wasm 2.0.0")
    decoder = (ooz/"build/ooz.js").read_text("utf-8").replace("export default Module;", "const oozFactory = Module;")
    decoder += "\n" + (ooz/"index.js").read_text("utf-8").split("\n",1)[1]
    resources["ooz.mjs"] = base64.b64encode(decoder.encode()).decode("ascii")
    resources["ooz-LICENSE.txt"] = base64.b64encode((ooz/"LICENSE").read_bytes()).decode("ascii")
    iced = runtime.parent / "iced-x86"
    if json.loads((iced / "package.json").read_text("utf-8"))["version"] != "1.21.0":
        raise ValueError("Expected iced-x86 1.21.0")
    # Adapt the npm loader to take the pinned Wasm bytes from the local HTML.
    loader = (iced / "iced_x86.js").read_text("utf-8")
    loader = loader[:loader.index("const path = require('path').join")] + loader[loader.index("const wasmModule = new WebAssembly.Module(bytes);"):]
    loader = loader.replace("const { TextDecoder, TextEncoder } = require(" + chr(96) + "util" + chr(96) + ");", "")
    loader = "const module = {exports:{}};\nconst bytes = self.icedBinary;\n" + loader + "\nexport default module.exports;\n"
    resources["iced.mjs"] = base64.b64encode(loader.encode()).decode("ascii")
    resources["iced.wasm"] = base64.b64encode((iced / "iced_x86_bg.wasm").read_bytes()).decode("ascii")
    resources["iced-license.txt"] = base64.b64encode((iced / "LICENSE.txt").read_bytes()).decode("ascii")
    template = (web / "index.html").read_text("utf-8")
    if public:
        template=template.replace("Satisfactory &nbsp; / &nbsp; Mod archives","Satisfactory &nbsp; / &nbsp; Public test")
        template=template.replace("Your files stay on this device.","Your files stay on this device. Use a current desktop browser for your own builds. Keep suspected malware out of this browser test.")
        template=template.replace('<footer>', '<p class="subtle">Static checks cannot certify a mod as safe. <a href="lookup.html">Check a fingerprint only</a> &middot; <a href="https://github.com/darylbwickham-design/lumi-con-site/tree/main/mod-inspector/source">Source and licences</a></p><footer>')
    assert template.count("__OFFLINE_FILES__") == 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(template.replace("__OFFLINE_FILES__", json.dumps(resources)), encoding="utf-8")
    print(dest, dest.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--definitions", type=Path,required=True, help="Verified snapshot from refresh_definitions.py")
    parser.add_argument("--public", action="store_true")
    args = parser.parse_args()
    build(args.runtime, args.dest, args.definitions, args.public)
