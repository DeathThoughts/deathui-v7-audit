#!/usr/bin/env python3
"""Offline camera/Gallery compatibility assembly from the hash-pinned booted E/B candidate."""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import stat
import subprocess
import tarfile
import zipfile

BASE = "f480bcec387c51a198f1be86b0bc29574bdf66fb7a1512c5a1c0ae4d03d2118e"
PAYLOAD = "24d06c39acf1951ccdec7e6947ea55aa9d1b7cc9ea7261180d0c03f5912951ec"
MATRIX = "23072a8d74102cc340d1302165a4fc65d5b88cb83cf91814eb58465bcdf8e987"
VENDORS = {"B": "eb898202efde34e749914689ea614fa3f51d7c93277b353552c1385a220d618e",
           "E": "e6b45278817f8ed541c729a6860ec87299da75237217bab0b16b2fe4f1708376"}
LIMITS = {"E": 6937096192, "B": 7211151360}
PROP = "system/build.prop"
RC = "system/etc/init/hdeath_vendor_overlay.rc"
OVERLAY = "system/etc/hdeath/vendor_overlay/etc/"
LIBS = {
    "libAIQSolution_MPI.camera.samsung.so",
    "libLocalTM_pcc.camera.samsung.so",
    "libMultiFrameProcessing30.camera.samsung.so",
    "libMultiFrameProcessing30.snapwrapper.camera.samsung.so",
    "libMultiFrameProcessing30Tuning.camera.samsung.so",
    "libSwIsp_core.camera.samsung.so",
    "libSwIsp_wrapper_v1.camera.samsung.so",
    "libhigh_dynamic_range.arcsoft.so",
}
AIP = {
    "BayerAIPhoto_PCC_Config-timestamp","PCC_Config_TTSR-timestamp",
    "localtm_tuning_data-timestamp","pcc_config_bayerAIPhoto_front.json",
    "pcc_config_bayerAIPhoto_wide.json","pcc_config_sr_m1_3k1_t.json",
    "pcc_config_sr_z8_gn3_w.json","pcc_front_night_flashoff.json",
    "pcc_front_night_flashon.json","pcc_tele1_night.json","pcc_tunefile_map.txt",
    "pcc_uw_night.json","pcc_wide_night.json",
}
PET = {"config_thresholds.json","studio_pd_cnn.info","studio_pd_cnn.tflite"}
ALLOW = {"system/lib64/"+n for n in LIBS} | {OVERLAY+"aip/config/"+n for n in AIP} | {OVERLAY+"petdetector/studio_pd/"+n for n in PET} | {RC}
PROPERTY = b"debug.stagefright.c2inputsurface=-1"
MATRIX_PATH = "system/etc/vintf/compatibility_matrix.device.xml"

def require(condition, message):
    if not condition:
        raise ValueError(message)

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def load_payload(path):
    require(sha(path)==PAYLOAD, "Payload ZIP hash mismatch")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names)==len(set(names)) and set(names)==ALLOW|{"SHA256SUMS","build.prop.line.txt"}, "Payload contains unexpected or missing paths")
        expected={}
        for line in z.read("SHA256SUMS").decode().splitlines():
            m=re.fullmatch(r"([0-9a-f]{64})  (.+)",line)
            require(m is not None,"Invalid checksum manifest")
            h,n=m.groups()
            require(n in ALLOW and n not in expected,"Unexpected checksum path")
            expected[n]=h
        require(expected.keys()==ALLOW,"Incomplete checksum manifest")
        data={n:z.read(n) for n in ALLOW}
        for n,b in data.items():
            require(digest(b)==expected[n],"Payload hash mismatch: "+n)
        require(z.read("build.prop.line.txt").strip()==PROPERTY,"Unexpected property")
        # Only the reviewed read-only overlay of the two camera/Gallery config subtrees is allowed.
        commands=[s.strip() for s in data[RC].decode().splitlines() if s.strip() and not s.lstrip().startswith("#")]
        require(commands==["on post-fs","mount overlay overlay /vendor/etc ro lowerdir=/system/etc/hdeath/vendor_overlay/etc:/vendor/etc"],"Unexpected init commands")
        for n in LIBS:
            b=data["system/lib64/"+n]
            require(b[:5]==b"\x7fELF\x02" and b[5]==1 and int.from_bytes(b[18:20],"little")==183,"Expected AArch64 ELF: "+n)
    return data

def add_property(b):
    lines=b.splitlines(keepends=True)
    matches=[i for i,l in enumerate(lines) if re.match(rb"^\s*debug\.stagefright\.c2inputsurface\s*=",l)]
    require(len(matches)<=1,"Duplicate recording property")
    if matches:
        i=matches[0]
        lines[i]=PROPERTY+b"\n"
        return b"".join(lines)
    return b+(b"" if not b or b.endswith(b"\n") else b"\n")+PROPERTY+b"\n"

def label(name, directory=False):
    if name.startswith(OVERLAY+"aip") or name.startswith(OVERLAY+"petdetector"):
        return "u:object_r:vendor_configs_file:s0"
    if name.startswith("system/lib64/"):
        return "u:object_r:system_lib_file:s0"
    return "u:object_r:system_file:s0"

def prepare(original, root, payload):
    expected={k:dict(v) for k,v in original.items()}
    overrides=dict(payload)
    require(PROP in original and original[PROP]["kind"]=="file","Missing stock build.prop")
    overrides[PROP]=add_property((root/PROP).read_bytes())
    suffix=b"\0" if bytes.fromhex(original[MATRIX_PATH]["xattrs"]["security.selinux"]).endswith(b"\0") else b""
    def make_record(name, kind, mode):
        parent=str(PurePosixPath(name).parent)
        return {"kind":kind,"mode":mode,"uid":0,"gid":0,
                "mtime_ns":expected[parent]["mtime_ns"],
                "xattrs":{"security.selinux":(label(name,kind=="dir").encode()+suffix).hex()}}
    def ensure_dir(name):
        if name in expected:
            require(expected[name]["kind"]=="dir","Non-directory parent: "+name)
            return
        ensure_dir(str(PurePosixPath(name).parent))
        expected[name]=make_record(name,"dir",stat.S_IFDIR|0o755)
    change=[]
    for n,b in sorted(overrides.items()):
        ensure_dir(str(PurePosixPath(n).parent))
        old=expected.get(n)
        if old:
            require(old["kind"]=="file" and "hardlink" not in old and (root/n).stat().st_nlink==1,"Existing non-standalone file: "+n)
            if n!=PROP and n not in {"system/lib64/"+l for l in LIBS}:
                require(old["sha256"]==digest(b),"Unexpected pre-existing config; refusing overwrite: "+n)
            r=dict(old)
        else:
            r=make_record(n,"file",stat.S_IFREG|0o644)
        r.update(size=len(b), sha256=digest(b))
        expected[n]=r
        if old!=r:
            change.append({"path":n,"old_sha256":old.get("sha256") if old else None,"new_sha256":r["sha256"]})
    return dict(sorted(expected.items())),overrides,change

def create_tar(tar,root,records,overrides,mtime):
    for name,r in records.items():
        t=tarfile.TarInfo(name)
        t.mode=stat.S_IMODE(r["mode"]); t.uid=r["uid"]; t.gid=r["gid"]
        t.mtime=r["mtime_ns"]//1000000000
        t.pax_headers={"mtime":mtime(r["mtime_ns"])}
        for k,v in r["xattrs"].items():
            t.pax_headers["SCHILY.xattr."+k]=bytes.fromhex(v).decode("utf-8","surrogateescape")
        kind=r["kind"]
        if kind=="dir":
            t.type=tarfile.DIRTYPE;tar.addfile(t)
        elif kind=="symlink":
            t.type=tarfile.SYMTYPE;t.linkname=r["target"];tar.addfile(t)
        elif kind=="device":
            import os
            t.type=tarfile.CHRTYPE if stat.S_ISCHR(r["mode"]) else tarfile.BLKTYPE
            t.devmajor=os.major(r["rdev"]);t.devminor=os.minor(r["rdev"]);tar.addfile(t)
        elif kind=="fifo":
            t.type=tarfile.FIFOTYPE;tar.addfile(t)
        elif "hardlink" in r:
            t.type=tarfile.LNKTYPE;t.linkname=r["hardlink"];tar.addfile(t)
        elif name in overrides:
            b=overrides[name];t.size=len(b);tar.addfile(t,io.BytesIO(b))
        else:
            t.size=r["size"]
            with (root/name).open("rb") as f:tar.addfile(t,f)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--payload", required=True,type=Path)
    ap.add_argument("--check-payload-only",action="store_true")
    for n in ("base","work","out","report"):ap.add_argument("--"+n,type=Path)
    a=ap.parse_args()
    data=load_payload(a.payload)
    print("Verified",len(data),"camera/Gallery input files",flush=True)
    if a.check_payload_only:return
    require(all((a.base,a.work,a.out,a.report)),"Missing build paths")
    # Reuse the already-tested read-only inventory and mount helpers.
    helpers=runpy.run_path(str(Path(__file__).with_name("build-eb-matrix-experiment.py")))
    capture,mount,unmount,mtime=(helpers[n] for n in ("capture","mount","unmount","mtime"))
    image=a.base/"system-OFFLINE.img"
    require(sha(image)==BASE,"Unexpected boot-tested system base")
    for model,h in VENDORS.items():
        require(sha(a.base/f"SM-A556{model}-vendor-OFFLINE.erofs")==h,"Vendor changed: "+model)
    a.work.mkdir();a.out.mkdir();a.report.mkdir(exist_ok=True)
    src=a.work/"source";dst=a.work/"readback";partial=a.work/"system.partial"
    mount(image,src)
    try:
        original=capture(src)
        require(original[MATRIX_PATH]["sha256"]==MATRIX,"Unexpected base VINTF")
        expected,overrides,changes=prepare(original,src,data)
        (a.report/"planned-file-changes.json").write_text(json.dumps(changes,indent=2)+"\n")
        print("Original entries",len(original),"expected",len(expected),"changed files",len(changes),flush=True)
        with subprocess.Popen(["mkfs.erofs","-zlz4hc","-C65536","--tar=f",str(partial)],stdin=subprocess.PIPE) as proc:
            with tarfile.open(fileobj=proc.stdin,mode="w|",format=tarfile.PAX_FORMAT,encoding="utf-8",errors="surrogateescape") as tar:
                create_tar(tar,src,expected,overrides,mtime)
            proc.stdin.close()
            require(proc.wait()==0,"EROFS build failed")
    finally:unmount(src)
    subprocess.run(["fsck.erofs","--extract",str(partial)],check=True)
    mount(partial,dst)
    try:
        actual=capture(dst)
        diff={"missing":sorted(expected.keys()-actual.keys()),"extra":sorted(actual.keys()-expected.keys()),
              "different":[{"path":n,"fields":[k for k in sorted(expected[n].keys()|actual[n].keys()) if expected[n].get(k)!=actual[n].get(k)]} for n in sorted(expected.keys()&actual.keys()) if expected[n]!=actual[n]]}
        (a.report/"filesystem-diff.json").write_text(json.dumps(diff,indent=2)+"\n")
        require(not any(diff.values()),"Unexpected filesystem changes; see filesystem-diff.json")
        require(actual[MATRIX_PATH]["sha256"]==MATRIX,"Base VINTF changed")
        for n,b in overrides.items():require(actual[n]["sha256"]==digest(b),"Readback mismatch: "+n)
    finally:unmount(dst)
    size=partial.stat().st_size
    require(all(size<=v for v in LIMITS.values()),"System exceeds stock size reference")
    target=a.out/"system-OFFLINE.img";partial.rename(target)
    for model,h in VENDORS.items():
        n=f"SM-A556{model}-vendor-OFFLINE.erofs";shutil.copyfile(a.base/n,a.out/n)
        require(sha(a.out/n)==h,"Vendor copy changed: "+model)
    report={"status":"EXPERIMENTAL_OFFLINE_NOT_FLASH_APPROVED","system_sha256":sha(target),"system_bytes":size,
            "base_sha256":BASE,"payload_sha256":PAYLOAD,"matrix_sha256":MATRIX,
            "verified_entries":len(actual),"vendor_sha256":VENDORS,"changes":changes,
            "runtime_validated":False,"previous_base_boot_confirmed":"SM-A556E",
            "notes":["Camera and Gallery fixes are tester-supplied; stock provenance is reported, not independently authenticated. The Super Night chain was described as hybrid.","No security policy, boot or regional vendor changes. Eight prior VINTF differences unresolved.","A556B and combined camera quality, recording, Gallery and overlay behavior remain untested."]}
    (a.report/"build-manifest.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="changes"},indent=2))
if __name__=="__main__":main()
