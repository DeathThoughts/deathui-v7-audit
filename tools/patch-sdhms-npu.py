#!/usr/bin/env python3
"""Preserve the donor SDHMS APK and handle an unavailable BYI4 NPU table."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile
import zipfile


DVFS_CLASS = "com/samsung/android/os/SemDvfsManager"
DVFS_DESCRIPTOR = f"L{DVFS_CLASS};"
METHOD_SIGNATURE = ".method public whitelist getSupportedFrequency(II)[I\n"
NPU_QUERY = 1342181378
METHOD_ENTRY = "    .registers 7\n\n    .line 459\n"
NULL_BRANCH = "    :cond_41\n    iget-object p1, p0, "
SOURCE_DEX = "classes6.dex"
SOURCE_SHA256 = "6fc123f227c176695c89765ff8596cfa7cc2e63af8cd79328572c672b888d6d3"


def patch_smali(source):
    start = source.index(METHOD_SIGNATURE) + len(METHOD_SIGNATURE)
    end = source.index(".end method", start)
    method = source[start:end]
    if method.count(METHOD_ENTRY) != 1 or method.count(NULL_BRANCH) != 1:
        raise ValueError("Unexpected SemDvfsManager frequency method layout")

    # The original method overwrites p2 with the result array, so keep the mode
    # in a local until we reach its existing null-result branch.
    method = method.replace(
        METHOD_ENTRY,
        "    .registers 8\n\n    move v4, p2\n\n    .line 459\n",
        1,
    )
    method = method.replace(
        NULL_BRANCH,
        f'''    :cond_41
    const/4 v0, 0x2
    if-ne v4, v0, :deathui_keep_null

    const v0, {NPU_QUERY:#x}
    if-ne p1, v0, :deathui_keep_null

    const-string v0, "com.sec.android.sdhms"
    iget-object v2, p0, {DVFS_DESCRIPTOR}->mProcName:Ljava/lang/String;
    invoke-virtual {{v0, v2}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :deathui_keep_null

    iget-object v2, p0, {DVFS_DESCRIPTOR}->mTagName:Ljava/lang/String;
    if-eqz v2, :deathui_keep_null

    const-string v0, "SIOP_PID/"
    invoke-virtual {{v2, v0}}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z
    move-result v0
    if-eqz v0, :deathui_keep_null

    # SDHMS safely handles an empty NPU table, but reverses a null fallback
    # table without checking it. Do not invent supported frequencies.
    const/4 v0, 0x0
    new-array v1, v0, [I
    return-object v1

    :deathui_keep_null
    iget-object p1, p0, ''',
        1,
    )
    return source[:start] + method + source[end:]


def run_smali(jadx_jar, command, *args):
    subprocess.run(
        ["java", "-cp", str(jadx_jar), f"com.android.tools.smali.{command}.Main", *map(str, args)],
        check=True,
    )


def patch_framework(source, output, jadx_jar):
    if output.exists():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory() as directory, zipfile.ZipFile(source) as old_jar:
        work = Path(directory)
        original = old_jar.read(SOURCE_DEX)
        if hashlib.sha256(original).hexdigest() != SOURCE_SHA256:
            raise ValueError(f"Unexpected donor {SOURCE_DEX}; verify the framework build")
        source_dex = work / SOURCE_DEX
        source_dex.write_bytes(original)
        smali = work / "smali"
        run_smali(jadx_jar, "baksmali", "disassemble", "-o", smali, source_dex)
        target = smali / f"{DVFS_CLASS}.smali"
        target.write_text(patch_smali(target.read_text()))

        patched = work / "patched.dex"
        # API 29 selects DEX 039, matching the donor's on-disk format.
        run_smali(jadx_jar, "smali", "assemble", "-a", "29", "-j", "1", "-o", patched, smali)
        patched_bytes = patched.read_bytes()
        if patched_bytes[:8] != original[:8]:
            raise ValueError("The assembled DEX version differs from the donor")

        decoded = work / "verification"
        run_smali(jadx_jar, "baksmali", "disassemble", "--classes", DVFS_DESCRIPTOR, "-o", decoded, patched)
        text = (decoded / f"{DVFS_CLASS}.smali").read_text()
        method = text.split(METHOD_SIGNATURE, 1)[1].split(".end method", 1)[0]
        for marker in ('"com.sec.android.sdhms"', '"SIOP_PID/"', f"{NPU_QUERY:#x}", "new-array v1, v0, [I"):
            if marker not in method:
                raise ValueError(f"Missing assembled fallback marker: {marker}")

        temporary = output.with_name(output.name + ".partial")
        try:
            with zipfile.ZipFile(temporary, "x") as new_jar:
                for entry in old_jar.infolist():
                    data = patched_bytes if entry.filename == SOURCE_DEX else old_jar.read(entry)
                    new_jar.writestr(entry, data)
            temporary.rename(output)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smali-jar", "--jadx-jar", required=True, type=Path)
    args = parser.parse_args()
    patch_framework(args.source, args.output, args.smali_jar)


if __name__ == "__main__":
    main()
