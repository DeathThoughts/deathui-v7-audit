#!/usr/bin/env python3
"""Normalize an unavailable NFCEE result at the Samsung NFC framework API."""
import argparse
import hashlib
from pathlib import Path
import runpy
import tempfile
from zipfile import ZipFile

SOURCE_SHA256 = "df853e496c746ee3651a9e9af407839bf605bdd8d673cf2e71108c6fffc084a8"
CLASS = "android/nfc/NfcOemExtension"
METHOD = ".method public whitelist getActiveNfceeList()Ljava/util/Map;\n"


def patch_smali(text):
    prefix, separator, remainder = text.partition(METHOD)
    method, end, tail = remainder.partition(".end method")
    old = "    check-cast v0, Ljava/util/Map;\n\n    return-object v0\n"
    if (not separator or not end or method.count(old) != 1
            or "new-instance v1, Ljava/util/HashMap;" not in method
            or "invoke-static {v0, v1}, Landroid/nfc/NfcAdapter;->callServiceReturn" not in method):
        raise ValueError("unexpected getActiveNfceeList bytecode")
    replacement = """    check-cast v0, Ljava/util/Map;

    if-nez v0, :deathui_return_nfcee_map

    return-object v1

    :deathui_return_nfcee_map
    return-object v0
"""
    return prefix + separator + method.replace(old, replacement, 1) + end + tail


def patch_dex(original, smali_jar):
    if hashlib.sha256(original).hexdigest() != SOURCE_SHA256:
        raise ValueError("unexpected donor NFC dex")

    run_smali = runpy.run_path(str(Path(__file__).with_name("patch-sdhms-npu.py")))["run_smali"]
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        source_dex = work / "source.dex"
        source_dex.write_bytes(original)
        smali = work / "smali"
        run_smali(smali_jar, "baksmali", "disassemble", "-j", "2", "-o", smali, source_dex)
        target = smali / f"{CLASS}.smali"
        target.write_text(patch_smali(target.read_text()))
        patched = work / "patched.dex"
        run_smali(smali_jar, "smali", "assemble", "-a", "29", "-j", "2", "-o", patched, smali)
        data = patched.read_bytes()
        if original[:8] != data[:8]:
            raise ValueError("assembled dex version differs from donor")
        verify = work / "verify"
        run_smali(smali_jar, "baksmali", "disassemble", "--classes", f"L{CLASS};", "-o", verify, patched)
        method = (verify / f"{CLASS}.smali").read_text().split(METHOD, 1)[1].split(".end method", 1)[0]
        lines = [line.strip() for line in method.splitlines() if line.strip()]
        branch = next((line for line in lines if line.startswith("if-nez v0, :")), None)
        if branch is None:
            raise ValueError("assembled dex lost the NFCEE fallback")
        index = lines.index(branch)
        if lines[index + 1:index + 4] != ["return-object v1", branch.split()[-1], "return-object v0"]:
            raise ValueError("assembled dex did not preserve both NFC return paths")
        return data


def patch_framework_jar(source, output, smali_jar):
    with ZipFile(source) as original:
        if original.namelist().count("classes.dex") != 1:
            raise ValueError("expected exactly one classes.dex in framework-nfc.jar")
        patched = patch_dex(original.read("classes.dex"), smali_jar)
        with ZipFile(output, "x") as updated:
            updated.comment = original.comment
            for info in original.infolist():
                data = patched if info.filename == "classes.dex" else original.read(info)
                updated.writestr(info, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smali-jar", type=Path, required=True)
    parser.add_argument("--framework-jar", action="store_true",
                        help="Patch classes.dex inside framework-nfc.jar")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    if args.framework_jar:
        patch_framework_jar(args.source, args.output, args.smali_jar)
    else:
        patched = patch_dex(args.source.read_bytes(), args.smali_jar)
        with args.output.open("xb") as stream:
            stream.write(patched)


if __name__ == "__main__":
    main()
