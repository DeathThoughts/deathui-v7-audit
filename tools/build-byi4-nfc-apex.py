#!/usr/bin/env python3
"""Rebuild the verified donor NFC APEX with authorized build signing keys."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import re
import runpy
import stat
import struct
import subprocess
import tempfile
from zipfile import ZIP_STORED, ZipFile


DONOR_CAPEX_SHA256 = "772f5a1576e5fe5382f5353d14890cd02ab894bc92cbebb48e08100bab41a464"
MODULE = "com.android.nfcservices"
FRAMEWORK = "/javalib/framework-nfc.jar"
APEX_PAYLOAD = "apex_payload.img"
PAYLOAD_FS_SIZE = 9_977_856
FILE_CONTEXT = b"u:object_r:system_file:s0\0"


def run(*args, work):
    return subprocess.check_output(args, cwd=work, text=True)


def rebuild_payload(donor, work, args):
    payload = work / APEX_PAYLOAD
    payload.write_bytes(donor.read(APEX_PAYLOAD))
    info = run("avbtool", "info_image", "--image", APEX_PAYLOAD, work=work)
    if not re.search(rf"^Original image size:\s+{PAYLOAD_FS_SIZE} bytes$", info, re.M):
        raise ValueError("unexpected donor NFC filesystem size")
    with payload.open("r+b") as stream:
        stream.truncate(PAYLOAD_FS_SIZE)

    def extract(path, destination):
        target = work / destination
        target.unlink(missing_ok=True)
        run("debugfs", "-R", f"dump {path} {destination}", APEX_PAYLOAD, work=work)
        return target.read_bytes()

    def metadata():
        info = run("debugfs", "-R", f"stat {FRAMEWORK}", APEX_PAYLOAD, work=work)
        (work / "file-context").unlink(missing_ok=True)
        run("debugfs", "-R", f"ea_get -f file-context {FRAMEWORK} security.selinux",
            APEX_PAYLOAD, work=work)
        label = (work / "file-context").read_bytes()
        mode = re.search(r"Type: regular\s+Mode:\s+(\d+)", info)
        ownership = re.search(r"User:\s+(\d+)\s+Group:\s+(\d+)", info)
        if not mode or not ownership:
            raise ValueError("missing NFC framework metadata")
        return mode[1], *ownership.groups(), label

    def inventory(directory):
        listing = run("debugfs", "-R", f"ls -p {directory}", APEX_PAYLOAD, work=work)
        paths = {}
        for line in listing.splitlines():
            if not line:
                continue
            _, inode, mode, uid, gid, name, *_ = line.split("/")
            if inode == "0" or name in (".", ".."):
                continue
            path = directory.rstrip("/") + "/" + name
            xattrs = run("debugfs", "-R", f"ea_list <{inode}>", APEX_PAYLOAD, work=work)
            if stat.S_ISDIR(int(mode, 8)):
                paths[path] = (mode, uid, gid, xattrs, None)
                paths.update(inventory(path))
            elif stat.S_ISREG(int(mode, 8)):
                digest = hashlib.sha256(extract(f"<{inode}>", "inventory-file")).hexdigest()
                paths[path] = (mode, uid, gid, xattrs, digest)
            else:
                raise ValueError(f"unexpected file type in verified NFC payload: {path}")
        return paths

    original_metadata = metadata()
    if original_metadata != ("0644", "1000", "1000", FILE_CONTEXT):
        raise ValueError("unexpected donor NFC framework metadata")
    extract(FRAMEWORK, "original.jar")
    expected = inventory("/")
    patch = runpy.run_path(str(Path(__file__).with_name("patch-nfc-nfcee.py")))
    patched_jar = work / "patched.jar"
    patch["patch_framework_jar"](work / "original.jar", patched_jar, args.smali_jar)
    commands = (
        f"rm {FRAMEWORK}\nwrite patched.jar {FRAMEWORK}\n"
        f"set_inode_field {FRAMEWORK} uid 1000\nset_inode_field {FRAMEWORK} gid 1000\n"
        f"set_inode_field {FRAMEWORK} mode 0100644\n"
        f"ea_set -f file-context {FRAMEWORK} security.selinux\n"
    )
    (work / "debugfs-commands").write_text(commands)
    run("debugfs", "-w", "-f", "debugfs-commands", APEX_PAYLOAD, work=work)
    run("e2fsck", "-fn", APEX_PAYLOAD, work=work)
    expected[FRAMEWORK] = (*expected[FRAMEWORK][:-1], hashlib.sha256(patched_jar.read_bytes()).hexdigest())
    if metadata() != original_metadata or inventory("/") != expected:
        raise ValueError("NFC payload readback differs from the expected contents or metadata")

    run("avbtool", "add_hashtree_footer", "--image", APEX_PAYLOAD, "--key", args.payload_key,
        "--algorithm", "SHA256_RSA4096", "--hash_algorithm", "sha256",
        "--do_not_generate_fec", "--prop", f"apex.key:{MODULE}", work=work)
    run("avbtool", "verify_image", "--image", APEX_PAYLOAD, "--key", args.payload_key, work=work)
    run("avbtool", "extract_public_key", "--key", args.payload_key, "--output", "apex_pubkey", work=work)
    if hashlib.sha256((work / "apex_pubkey").read_bytes()).hexdigest() != args.payload_pubkey_sha256.lower():
        raise ValueError("NFC APEX payload key differs from the expected build key")


def sign_container(donor, work, args):
    replacements = {name: (work / name).read_bytes() for name in (APEX_PAYLOAD, "apex_pubkey")}
    preserved = {}
    with ZipFile(work / "unsigned.apex", "x") as unsigned:
        for entry in donor.infolist():
            if entry.filename.startswith("META-INF/"):
                continue
            if entry.filename == APEX_PAYLOAD:
                entry.compress_type = ZIP_STORED
                offset = unsigned.fp.tell() + 30 + len(APEX_PAYLOAD) + 4
                padding = -offset % 4096
                entry.extra = struct.pack("<HH", 0xD935, padding) + bytes(padding)
            if entry.filename in replacements:
                data = replacements[entry.filename]
            else:
                data = preserved[entry.filename] = donor.read(entry)
            unsigned.writestr(entry, data)
    run("apksigner", "sign", "--key", args.container_key, "--cert", args.container_cert,
        "--min-sdk-version", "36", "--v1-signing-enabled", "false",
        "--v2-signing-enabled", "false", "--v3-signing-enabled", "true",
        "--v4-signing-enabled", "false", "--out", "signed.apex", "unsigned.apex", work=work)
    verification = run("apksigner", "verify", "--min-sdk-version", "36", "--max-sdk-version", "37",
                       "--verbose", "--print-certs", "signed.apex", work=work)
    cert = re.findall(r"^Signer #\d+ certificate SHA-256 digest: ([0-9a-f]+)$", verification, re.M)
    if ("Verified using v3 scheme (APK Signature Scheme v3): true" not in verification
            or cert != [args.container_cert_sha256.lower()]):
        raise ValueError("NFC APEX container did not verify with the expected signing certificate")
    signed = work / "signed.apex"
    with ZipFile(signed) as apex, signed.open("rb") as stream:
        entry = apex.getinfo(APEX_PAYLOAD)
        stream.seek(entry.header_offset + 26)
        name_size, extra_size = struct.unpack("<HH", stream.read(4))
        if (entry.compress_type != ZIP_STORED
                or (entry.header_offset + 30 + name_size + extra_size) % 4096
                or any(apex.read(name) != data for name, data in (preserved | replacements).items())):
            raise ValueError("signed NFC APEX changed its contents or payload alignment")
    return signed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("donor_capex", type=Path)
    parser.add_argument("output", type=Path, help="Signed, uncompressed APEX staging output")
    for name in ("smali-jar", "payload-key", "container-key", "container-cert"):
        parser.add_argument("--" + name, type=lambda path: Path(path).resolve(strict=True), required=True)
    parser.add_argument("--container-cert-sha256", required=True)
    parser.add_argument("--payload-pubkey-sha256", required=True,
                        help="SHA-256 of the trusted AVB-format APEX public key")
    args = parser.parse_args()
    source = args.donor_capex.read_bytes()
    if hashlib.sha256(source).hexdigest() != DONOR_CAPEX_SHA256:
        parser.error("unverified donor NFC CAPEX")
    if args.output.exists():
        parser.error("output already exists")
    if args.output.suffix != ".apex":
        parser.error("output must have an .apex suffix")
    with (ZipFile(io.BytesIO(source)) as capex,
          ZipFile(io.BytesIO(capex.read("original_apex"))) as donor,
          tempfile.TemporaryDirectory(dir=args.output.parent) as directory):
        work = Path(directory).resolve()
        payload_key = run("openssl", "pkey", "-in", args.payload_key, "-pubout", work=work)
        container_key = run("openssl", "x509", "-in", args.container_cert, "-pubkey", "-noout", work=work)
        if payload_key == container_key:
            parser.error("APEX payload and container require distinct keys")
        rebuild_payload(donor, work, args)
        signed = sign_container(donor, work, args)
        os.link(signed, args.output)


if __name__ == "__main__":
    main()
