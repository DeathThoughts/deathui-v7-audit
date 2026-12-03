#!/usr/bin/env python3
"""Normalize the donor NFC HAL's unavailable NFCEE result before Binder returns."""
import argparse
import hashlib
from pathlib import Path
import re
import runpy
import tempfile

SOURCE_SHA256 = "bb7030fd0563b7621278e67f39be16fb59f4d8d3409d89d497f1415d33309435"
CLASS = "com/android/nfc/NfcService$NfcAdapterService"
METHOD = ".method public fetchActiveNfceeList()Ljava/util/Map;\n"


def patch_smali(text):
    prefix, separator, remainder = text.partition(METHOD)
    method, end, tail = remainder.partition(".end method")
    old = "    move-result-object p0\n\n    return-object p0\n"
    if not separator or not end or method.count(old) != 1:
        raise ValueError("unexpected fetchActiveNfceeList bytecode")
    matches = re.findall(r"(?m)^    if-eqz v1, (:\w+)\n", method)
    if len(matches) != 1 or f"    {matches[0]}\n    return-object v0\n" not in method:
        raise ValueError("the original empty-map fallback was not found")
    replacement = (
        "    move-result-object p0\n\n"
        f"    if-eqz p0, {matches[0]}\n\n"
        "    return-object p0\n"
    )
    return prefix + separator + method.replace(old, replacement, 1) + end + tail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dex", type=Path)
    parser.add_argument("output_dex", type=Path)
    parser.add_argument("--smali-jar", type=Path, required=True)
    args = parser.parse_args()
    original = args.source_dex.read_bytes()
    if hashlib.sha256(original).hexdigest() != SOURCE_SHA256:
        parser.error("unexpected donor NFC dex")
    if args.output_dex.exists():
        parser.error("output already exists")

    run_smali = runpy.run_path(str(Path(__file__).with_name("patch-sdhms-npu.py")))["run_smali"]
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        smali = work / "smali"
        run_smali(args.smali_jar, "baksmali", "disassemble", "-j", "2", "-o", smali, args.source_dex)
        target = smali / f"{CLASS}.smali"
        target.write_text(patch_smali(target.read_text()))
        patched = work / "patched.dex"
        run_smali(args.smali_jar, "smali", "assemble", "-a", "29", "-j", "2", "-o", patched, smali)
        data = patched.read_bytes()
        if original[:8] != data[:8]:
            raise ValueError("assembled dex version differs from donor")
        verify = work / "verify"
        run_smali(args.smali_jar, "baksmali", "disassemble", "--classes", f"L{CLASS};", "-o", verify, patched)
        method = (verify / f"{CLASS}.smali").read_text().split(METHOD, 1)[1].split(".end method", 1)[0]
        branch = re.search(r"(?m)^    if-eqz p0, (:\w+)\n\n    return-object p0\n", method)
        if not branch or f"    {branch[1]}\n    return-object v0\n" not in method:
            raise ValueError("assembled dex lost the NFCEE fallback")
        with args.output_dex.open("xb") as stream:
            stream.write(data)


if __name__ == "__main__":
    main()
