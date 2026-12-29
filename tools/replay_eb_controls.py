"""Compare unmodified One UI 7 controls with the frozen matrix on each saved vendor."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import compare_eb_reference as reference
import eb_release as eb

MANIFEST = "system/etc/vintf/manifest.xml"


def findings(rc, output):
    """Accept exactly one complete incompatible result from this pinned experiment."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", output).replace("\r\n", "\n")
    verdicts = re.findall(r"^(?:IN)?COMPATIBLE$", text, re.M)
    eb.require(rc == 65 and verdicts == ["INCOMPATIBLE"], "Unexpected checker result. Review the new verdict.")
    blocks = re.findall(r"following instances are in the device manifest but not specified in "
                        r"framework compatibility matrix:\s*(.*?)Suggested fix:", text, re.S | re.I)
    eb.require(len(blocks) == 1, "Missing or ambiguous VINTF diagnostic")
    rows = [s.strip() for s in blocks[0].splitlines() if s.strip()]
    eb.require(rows and len(rows) == len(set(rows)), "Empty or duplicate VINTF findings")
    return sorted(rows)


def evaluate(checker, framework, device, expected):
    matrix = framework / reference.FW
    eb.require(eb.file_hash(matrix) == expected["matrix_sha256"], "Wrong matrix for this comparison")
    args = [str(checker), "--check-compat"]
    for base, partitions in ((framework, ("system", "system_ext", "product")), (device, ("vendor", "odm", "apex"))):
        for part in partitions:
            path = base / part
            path.mkdir(exist_ok=True)
            args += ["--dirmap", f"/{part}:{path.resolve()}"]
    for prop in expected["properties"]:
        args += ["--property", prop]
    proc = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=60)
    observed = findings(proc.returncode, proc.stdout + "\n" + proc.stderr)
    eb.require(observed == expected["unmatched"], "Checker findings changed. Review individual interfaces.")
    return proc.returncode, set(observed)


def byi1_trials(checker, framework, device, target, cases, key):
    """Isolate the two framework XMLs selected by the A55 BYI1 target recipe.

    Only archived XML is used. Keep the device, APEX list, remaining framework
    fragments and checker properties fixed. Never emit a replacement XML.
    """
    eb.require(set(target) == {MANIFEST, reference.FW}, "Expected exactly two BYI1 inputs")
    stock, frozen = cases["control-7-B"], cases["candidate-" + key]
    eb.require(eb.digest(target[reference.FW]) == stock["matrix_sha256"], "Unexpected BYI1 matrix")
    eb.require(eb.file_hash(framework / reference.FW) == frozen["matrix_sha256"], "Unexpected starting matrix")
    eb.require(stock["properties"] == frozen["properties"], "Different checker properties")
    trials = {}
    for name, paths in (("manifest_only", (MANIFEST,)), ("matrix_only", (reference.FW,)),
                        ("both", (reference.FW, MANIFEST))):
        with TemporaryDirectory() as tmp:
            copy = shutil.copytree(framework, Path(tmp) / "framework")
            for path in paths:
                (copy / path).write_bytes(target[path])
            expected = stock if reference.FW in paths else frozen
            rc, unmatched = evaluate(checker, copy, device, expected)
            trials[name] = {"rc": rc, "unmatched": sorted(unmatched),
                            "matrix_sha256": eb.file_hash(copy / reference.FW),
                            "manifest_sha256": eb.file_hash(copy / MANIFEST)}
    return trials


def replay(inputs, checker):
    ref = eb.load()
    cases = reference.read()["cases"]
    eb.require(eb.file_hash(checker) == reference.CHECKER, "Unexpected checkvintf binary")
    for key in ("base", "validation", "stock_E", "stock_B"):
        eb.check_report(ref, key, inputs / (key + ".zip"))
    with ZipFile(inputs / "base.zip") as z:
        readback = z.read("matrix-readback.xml")
    with ZipFile(inputs / "stock_B.zip") as z:
        target = {path: z.read("xml/stock/" + path) for path in (reference.FW, MANIFEST)}
    result = {"commit": ref["commit"], "checker": reference.CHECKER, "models": {},
              "scope": "offline XML snapshots", "flash_approved": False, "hardware_verified": False}
    for model, firmware in eb.MODELS.items():
        key = model[-1]
        with TemporaryDirectory() as tmp, ZipFile(inputs / f"stock_{key}.zip") as z:
            # The archives were verified above. Stage only XML in a fresh directory per model.
            for name in z.namelist():
                if name.startswith("xml/") and name.endswith(".xml"):
                    z.extract(name, tmp)
            xml = Path(tmp) / "xml"
            device = xml / "vendor"
            (device / "apex").mkdir(exist_ok=True)
            (device / "apex/apex-info-list.xml").write_bytes(z.read(f"{key}-apex-info-list.xml"))
            recorded = findings(int(z.read(f"{key}-stock-control-exit-code.txt")),
                                z.read(f"{key}-stock-control-checkvintf.log").decode(errors="replace"))
            stock_rc, stock = evaluate(checker, xml / "stock", device, cases["control-7-" + key])
            eb.require(stock == set(recorded), "Stock replay differs from original control")
            # The frozen build retained the base matrix. Never synthesize a new declaration.
            (xml / "rom" / reference.FW).write_bytes(readback)
            candidate_rc, candidate = evaluate(checker, xml / "rom", device, cases["candidate-" + key])
            trials = byi1_trials(checker, xml / "rom", device, target, cases, key)
        result["models"][model] = {
            "firmware": firmware, "stock_rc": stock_rc, "candidate_rc": candidate_rc,
            "common": sorted(stock & candidate), "candidate_only": sorted(candidate - stock),
            "stock_only": sorted(stock - candidate),
            "byi1_framework_trials": trials,
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path.cwd())
    parser.add_argument("--checker", type=Path, default=Path("hosttools/bin/checkvintf"))
    report = parser.parse_args()
    result = replay(report.inputs, report.checker.resolve())
    for model, data in result["models"].items():
        for name, row in data["byi1_framework_trials"].items():
            print(model, "BYI1 XML", name, "exit", row["rc"], "unmatched", len(row["unmatched"]),
                  file=sys.stderr)
    print(json.dumps(result, indent=2))
