"""Compare unmodified One UI 7 controls with the frozen matrix on each saved vendor."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import compare_eb_reference as reference
import eb_release as eb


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


def replay(inputs, checker):
    ref = eb.load()
    cases = reference.read()["cases"]
    eb.require(eb.file_hash(checker) == reference.CHECKER, "Unexpected checkvintf binary")
    for key in ("base", "validation", "stock_E", "stock_B"):
        eb.check_report(ref, key, inputs / (key + ".zip"))
    with ZipFile(inputs / "base.zip") as z:
        readback = z.read("matrix-readback.xml")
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
        result["models"][model] = {
            "firmware": firmware, "stock_rc": stock_rc, "candidate_rc": candidate_rc,
            "common": sorted(stock & candidate), "candidate_only": sorted(candidate - stock),
            "stock_only": sorted(stock - candidate),
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path.cwd())
    parser.add_argument("--checker", type=Path, default=Path("hosttools/bin/checkvintf"))
    report = parser.parse_args()
    print(json.dumps(replay(report.inputs, report.checker.resolve()), indent=2))
