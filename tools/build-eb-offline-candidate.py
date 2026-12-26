#!/usr/bin/env python3
"""Prepare an offline shared-system candidate, with separately verified E/B vendors.

No install commands, AVB changes, cross-model trusted firmware, or runtime
approval. Input bundle and system are pinned to previously successful CI runs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET

SYSTEM_SHA = "f35c48bde7b20bde8a80dff6a19476aeb87e2639458494fc6d6b3660adec0a64"
SYSTEM_SIZE = 6403158016
BUNDLE_SHA = "e9bd3674917bfe213423b681d7a37939e54f0c8b3cca3f98538144f1210e39e5"
SGPU_SHA = "9e12a3f43826d1719f08f3002a7aaaf27bf46e8bb7947bae36a1f37b0106836d"
SIZES = {"B":7211151360,"E":6937096192}
VENDOR_SIZES = {"B":1481334784,"E":1480421376}

def require(ok,msg):
    if not ok: raise ValueError(msg)

def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def run(*args):
    subprocess.run([str(a) for a in args],check=True)

def read(p):
    return json.loads(p.read_text())

def unpack_bundle(bundle,dest):
    require(sha(bundle)==BUNDLE_SHA,"Unrecognized source bundle")
    dest.mkdir(parents=True,exist_ok=False)
    manifest={}
    with tarfile.open(bundle,"r:gz") as t:
        for m in t:
            require(m.isfile(),"Unexpected bundle entry")
            parts=m.name.split("/")
            require(len(parts)==2 and parts[0] in ("manifest","objects") and parts[1] not in ("",".","..") or m.name=="README.txt","Unsafe bundle entry")
            if m.name=="README.txt": continue
            p=dest/m.name
            p.parent.mkdir(exist_ok=True)
            with t.extractfile(m) as src,p.open("xb") as dst:
                import shutil
                shutil.copyfileobj(src,dst,8*1024*1024)
    manifest=read(dest/"manifest/objects.json")
    require(set(manifest)=={p.name for p in (dest/"objects").iterdir()},"Object set mismatch")
    for h,size in manifest.items():
        p=dest/"objects"/h
        require(p.stat().st_size==size and sha(p)==h,"Object verification failed: "+h)
    return read(dest/"manifest/common.json"),{m:read(dest/("manifest/"+m+".json")) for m in ("B","E")}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--system",type=Path,required=True)
    p.add_argument("--bundle",type=Path,required=True)
    p.add_argument("--integration",type=Path,required=True)
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    a.work=a.work.resolve(); a.out=a.out.resolve()
    sys.path.insert(0,str(a.integration.resolve()/"scripts"))
    from stage_vendor_base import archive, verify_archive, collect
    from test_vendor_erofs import part_records
    require(a.system.stat().st_size==SYSTEM_SIZE and sha(a.system)==SYSTEM_SHA,"Incorrect system source")
    a.out.mkdir(parents=True,exist_ok=False)
    a.work.mkdir(parents=True,exist_ok=False)
    root=a.work/"source"
    common,variants=unpack_bundle(a.bundle,root)
    store=root/"objects"
    result={"status":"OFFLINE_CANDIDATE_ONLY","system":{"sha256":SYSTEM_SHA,"bytes":SYSTEM_SIZE},
            "models":{},"runtime_validated":False,"flashable":False,"single_vendor_image":False,
            "limitations":["No full checkvintf or hardware validation.",
                           "Stock image sizes are not verified logical partition allocations.",
                           "No boot, ODM, AVB or other security configuration is changed.",
                           "Separate vendor images retain model-specific firmware and security declarations."]}
    for m in ("B","E"):
        require(not common.keys() & variants[m].keys(),"Overlapping model manifest")
        expected={**common,**variants[m]}
        require(expected["vendor/lib64/libSGPUOpenCL.so"]["sha256"]==SGPU_SHA,"SGPU correction missing")
        records=part_records(expected,"vendor")
        tar=a.work/(m+"-vendor.tar")
        archive(tar,records,store)
        verify_archive(tar,records)
        img=a.out/("SM-A556"+m+"-vendor-OFFLINE.erofs")
        run("mkfs.erofs","--tar=f","-zlz4hc",img,tar)
        run("fsck.erofs",img)
        tar.unlink()
        mounted=a.work/m
        (mounted/"vendor").mkdir(parents=True)
        (mounted/"odm").mkdir()
        run("mount","-t","erofs","-o","loop,ro,nodev,nosuid,noexec",img,mounted/"vendor")
        try:
            actual=collect(mounted,store)
            actual={k:v for k,v in actual.items() if k=="vendor" or k.startswith("vendor/")}
            wanted={k:v for k,v in expected.items() if k=="vendor" or k.startswith("vendor/")}
            require(actual==wanted,"Vendor filesystem readback mismatch: "+m)
            require(sha(mounted/"vendor/lib64/libSGPUOpenCL.so")==SGPU_SHA,"SGPU readback mismatch")
            manifest=ET.parse(mounted/"vendor/etc/vintf/manifest.xml").getroot()
            require(manifest.get("target-level")=="8","Unexpected stock FCM")
        finally:
            run("umount",mounted/"vendor")
        require(img.stat().st_size<=VENDOR_SIZES[m],"Vendor larger than stock image reference")
        result["models"]["SM-A556"+m]={"vendor_file":img.name,"vendor_sha256":sha(img),
                 "vendor_bytes":img.stat().st_size,"stock_system_size":SIZES[m],
                 "system_headroom_vs_stock_bytes":SIZES[m]-SYSTEM_SIZE,
                 "vendor_readback_exact":True,"sgpu_verified":True,"fcm_level":8,
                 "keep_original_model_odm":True}
    (a.out/"candidate-manifest.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()
