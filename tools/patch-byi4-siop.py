#!/usr/bin/env python3
"""Serve the authenticated A55 BYI4 SIOP model to the signed donor SDHMS."""
import argparse
import base64
import hashlib
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile


ASSET_MANAGER = "android/content/res/AssetManager"
ASSET_MANAGER_DESCRIPTOR = f"L{ASSET_MANAGER};"
SOURCE_DEX = "classes.dex"
FRAMEWORK_DEX_SHA256 = "5af0a5c2a1df6d66779e0d18e8b41fac383d9a14e07e4d3da4b787c94911293f"
STOCK_SDHMS_SHA256 = "ad661229fa06bb8827e05538e17ce0379fb66253b2e3e8eec28056e9e85e58dd"
DONOR_SDHMS_SHA256 = "7a0fcd54afdd969235c1244a5a83d83af30dca138d8dbbc3ef62abf3c1d05152"
STOCK_POLICY_SHA256 = "e893a47329c19518b55f2a1c6b01737c82acc0c6253b8c10461ae9dd51dd007c"
ADAPTED_POLICY_SHA256 = "a3ea4b9dc11e87661e2c99fbebfef42f3ce6473ebfa43987d5dafbc6c273ba89"
STOCK_POLICY = "res/raw/siop_a55x_s5e8845.xml"
DONOR_PROFILE_NAME = "siop_r14s_s5e9955"
# The verified donor's OverheatComplexType enum has no legacy DeX controller.
DONOR_OVERHEAT_TYPES = {"LTB", "LCD", "GDM", "GDMLTB", "SS", "EMR"}
LEGACY_DEX_ENTRY = rb'^[ \t]*<DEX\s+formula="SKIN"\s+temp="470"\s*/>[ \t]*\r?\n'
OPEN_METHOD = re.compile(
    r"^\.method [^\n]*\bopen\(Ljava/lang/String;I\)Ljava/io/InputStream;\n"
    r"    \.registers (\d+)\n",
    re.M,
)


def adapted_policy(stock_sdhms):
    stock = stock_sdhms.read_bytes()
    digest = hashlib.sha256(stock).hexdigest()
    if digest == STOCK_SDHMS_SHA256:
        with ZipFile(stock_sdhms) as apk:
            stock = apk.read(STOCK_POLICY)
    if hashlib.sha256(stock).hexdigest() != STOCK_POLICY_SHA256:
        raise ValueError("the input is not the verified A556E BYI4 model policy or SDHMS APK")
    policy = ET.fromstring(stock)
    complex_policy = policy.find("./overheatcontrol/complex")
    if (policy.tag != "siop_document" or complex_policy is None
            or not policy.findall('.//limiter[@name="GPUFreqMax"]')):
        raise ValueError("unexpected BYI4 model policy")
    dex = complex_policy.findall("DEX")
    if len(dex) != 1 or dex[0].attrib != {"formula": "SKIN", "temp": "470"}:
        raise ValueError("unexpected legacy DeX thermal rule")

    # The donor has no execution path for this controller. Keep the other
    # BYI4 thresholds, sensor formulas, and rule ordering byte-for-byte.
    updated, count = re.subn(LEGACY_DEX_ENTRY, b"", stock, flags=re.M)
    complex_policy.remove(dex[0])
    if (count != 1 or ET.tostring(ET.fromstring(updated)) != ET.tostring(policy)
            or {entry.tag for entry in complex_policy} - DONOR_OVERHEAT_TYPES):
        raise ValueError("BYI4 policy contains unsupported thermal rules")
    if hashlib.sha256(updated).hexdigest() != ADAPTED_POLICY_SHA256:
        raise ValueError("adapted BYI4 policy does not match the verified reference")
    return updated


def packaged_policy(stock_sdhms):
    # Keep the input format expected by the donor SDHMS model asset reader.
    iv = os.urandom(16)
    key = hashlib.sha256(DONOR_PROFILE_NAME.encode()).hexdigest()
    encrypted = subprocess.run(
        ["openssl", "enc", "-aes-256-cbc", "-K", key, "-iv", iv.hex()],
        input=adapted_policy(stock_sdhms), capture_output=True, check=True,
    ).stdout
    return base64.b64encode(iv + encrypted).decode("ascii")


def patch_smali(source, policy):
    match = OPEN_METHOD.search(source)
    # The instance method has three parameter registers; v0/v1 must be locals.
    if not match or not 5 <= int(match[1]) <= 16:
        raise ValueError("unexpected AssetManager.open method layout")
    marker = ":deathui_open_original_asset"
    if marker in source:
        raise ValueError("AssetManager already contains the DeathUI policy dispatch")
    # This path is specific to the signed SDHMS process and its model asset.
    dispatch = f"""
    const-string v0, "siop_model"
    invoke-virtual {{v0, p1}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, {marker}

    invoke-static {{}}, Landroid/app/ActivityThread;->currentPackageName()Ljava/lang/String;
    move-result-object v0
    const-string v1, "com.sec.android.sdhms"
    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, {marker}

    const-string/jumbo v0, "{policy}"
    const/4 v1, 0x0
    invoke-static {{v0, v1}}, Landroid/util/Base64;->decode(Ljava/lang/String;I)[B
    move-result-object v0
    new-instance v1, Ljava/io/ByteArrayInputStream;
    invoke-direct {{v1, v0}}, Ljava/io/ByteArrayInputStream;-><init>([B)V
    return-object v1

    {marker}
"""
    return source[:match.end()] + dispatch + source[match.end():]


def verify_embedded_policy(method):
    entries = re.findall(r'^    const-string/jumbo v0, "([A-Za-z0-9+/=]+)"$', method, re.M)
    if len(entries) != 1:
        raise ValueError("expected one encoded SIOP policy in AssetManager.open")
    sealed = base64.b64decode(entries[0], validate=True)
    key = hashlib.sha256(DONOR_PROFILE_NAME.encode()).hexdigest()
    decoded = subprocess.run(
        ["openssl", "enc", "-d", "-aes-256-cbc", "-K", key, "-iv", sealed[:16].hex()],
        input=sealed[16:], capture_output=True, check=True,
    ).stdout
    if hashlib.sha256(decoded).hexdigest() != ADAPTED_POLICY_SHA256:
        raise ValueError("assembled AssetManager does not contain the verified BYI4 policy")


def patch_framework(source, stock_sdhms, output, smali_jar):
    if output.exists():
        raise FileExistsError(output)
    policy = packaged_policy(stock_sdhms)
    run_smali = runpy.run_path(str(Path(__file__).with_name("patch-sdhms-npu.py")))["run_smali"]

    with tempfile.TemporaryDirectory() as directory, ZipFile(source) as original:
        work = Path(directory)
        dex = original.read(SOURCE_DEX)
        if hashlib.sha256(dex).hexdigest() != FRAMEWORK_DEX_SHA256:
            raise ValueError("unexpected donor AssetManager dex")
        source_dex = work / "source.dex"
        source_dex.write_bytes(dex)

        smali = work / "smali"
        run_smali(smali_jar, "baksmali", "disassemble", "-j", "2", "-o", smali, source_dex)
        target = smali / f"{ASSET_MANAGER}.smali"
        target.write_text(patch_smali(target.read_text(), policy))
        assembled = work / "patched.dex"
        run_smali(smali_jar, "smali", "assemble", "-a", "29", "-j", "2", "-o", assembled, smali)
        patched = assembled.read_bytes()
        if patched[:8] != dex[:8]:
            raise ValueError("assembled dex version differs from donor")

        verify = work / "verify"
        run_smali(smali_jar, "baksmali", "disassemble", "--classes", ASSET_MANAGER_DESCRIPTOR,
                  "-o", verify, assembled)
        source = (verify / f"{ASSET_MANAGER}.smali").read_text()
        match = OPEN_METHOD.search(source)
        if not match:
            raise ValueError("patched AssetManager.open method missing")
        method = source[match.end():].split(".end method", 1)[0]
        for marker in (policy, '"com.sec.android.sdhms"', '"siop_model"', "->nativeOpenAsset"):
            if marker not in method:
                raise ValueError("assembled AssetManager lost its policy dispatch or original path")
        verify_embedded_policy(method)

        staged = output.with_name(output.name + ".partial")
        try:
            with ZipFile(staged, "x") as updated:
                for entry in original.infolist():
                    data = patched if entry.filename == SOURCE_DEX else original.read(entry)
                    updated.writestr(entry, data)
            staged.rename(output)
        finally:
            staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", type=Path)
    parser.add_argument("stock_sdhms", type=Path, help="Verified BYI4 APK or its extracted model XML")
    parser.add_argument("output", type=Path)
    parser.add_argument("--smali-jar", required=True, type=Path)
    args = parser.parse_args()
    patch_framework(args.framework, args.stock_sdhms, args.output, args.smali_jar)


if __name__ == "__main__":
    main()
