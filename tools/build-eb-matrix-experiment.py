#!/usr/bin/env python3
"""Build an offline, non-flash-approved system image with one tested XML replacement."""
import argparse, hashlib, io, json, os, pathlib, shutil, stat, subprocess, tarfile
P=pathlib.Path
SYSTEM_SHA="f35c48bde7b20bde8a80dff6a19476aeb87e2639458494fc6d6b3660adec0a64"
OLD="2203bae22617bca212e9c715027d47e8d24c4df29d35224a22107ebf4156356d"
NEW="23072a8d74102cc340d1302165a4fc65d5b88cb83cf91814eb58465bcdf8e987"
TARGET="system/etc/vintf/compatibility_matrix.device.xml"
VENDORS={"B":"eb898202efde34e749914689ea614fa3f51d7c93277b353552c1385a220d618e","E":"e6b45278817f8ed541c729a6860ec87299da75237217bab0b16b2fe4f1708376"}
LIMITS={"E":6937096192,"B":7211151360}
def req(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def walk(root):
    items=[root]
    for base,dirs,files in os.walk(root,followlinks=False):
        items.extend(P(base)/n for n in dirs+files)
    return sorted(items,key=lambda p:p.relative_to(root).as_posix())
def attrs(p):
    return {k:os.getxattr(p,k,follow_symlinks=False) for k in sorted(os.listxattr(p,follow_symlinks=False))}
def capture(root):
    records={};links={}
    for p in walk(root):
        name=p.relative_to(root).as_posix()
        st=p.lstat()
        r={"mode":st.st_mode,"uid":st.st_uid,"gid":st.st_gid,"mtime_ns":st.st_mtime_ns,"xattrs":{k:v.hex() for k,v in attrs(p).items()}}
        if stat.S_ISREG(st.st_mode):
            r.update(kind="file",size=st.st_size,sha256=sha(p))
            if st.st_nlink>1:
                key=(st.st_dev,st.st_ino)
                if key in links:r["hardlink"]=links[key]
                else:links[key]=name
        elif stat.S_ISDIR(st.st_mode):r["kind"]="dir"
        elif stat.S_ISLNK(st.st_mode):r.update(kind="symlink",target=os.readlink(p))
        elif stat.S_ISCHR(st.st_mode) or stat.S_ISBLK(st.st_mode):r.update(kind="device",rdev=st.st_rdev)
        elif stat.S_ISFIFO(st.st_mode):r["kind"]="fifo"
        else:raise ValueError("Unsupported filesystem node "+name)
        records[name]=r
    return records
def mtime(ns):
    sec,frac=divmod(abs(ns),1000000000)
    return ("-" if ns<0 else "")+str(sec)+"."+str(frac).zfill(9)
def emit(tar,root,records,replacement):
    for name,r in records.items():
        t=tarfile.TarInfo(name)
        t.mode=stat.S_IMODE(r["mode"]);t.uid=r["uid"];t.gid=r["gid"]
        t.mtime=r["mtime_ns"]//1000000000
        t.pax_headers={"mtime":mtime(r["mtime_ns"])}
        for k,v in r["xattrs"].items():
            t.pax_headers["SCHILY.xattr."+k]=bytes.fromhex(v).decode("utf-8","surrogateescape")
        if r["kind"]=="dir":t.type=tarfile.DIRTYPE;tar.addfile(t)
        elif r["kind"]=="symlink":t.type=tarfile.SYMTYPE;t.linkname=r["target"];tar.addfile(t)
        elif r["kind"]=="device":
            t.type=tarfile.CHRTYPE if stat.S_ISCHR(r["mode"]) else tarfile.BLKTYPE
            t.devmajor=os.major(r["rdev"]);t.devminor=os.minor(r["rdev"]);tar.addfile(t)
        elif r["kind"]=="fifo":t.type=tarfile.FIFOTYPE;tar.addfile(t)
        elif "hardlink" in r:
            t.type=tarfile.LNKTYPE;t.linkname=r["hardlink"];tar.addfile(t)
        elif name==TARGET:
            t.size=len(replacement);tar.addfile(t,io.BytesIO(replacement))
        else:
            t.size=r["size"]
            with (root/name).open("rb") as f:tar.addfile(t,f)
def mount(image,dest):
    dest.mkdir()
    subprocess.run(["mount","-t","erofs","-o","loop,ro,nodev,nosuid,noexec",str(image),str(dest)],check=True)
def unmount(dest):
    subprocess.run(["umount",str(dest)],check=True)
def main():
    p=argparse.ArgumentParser()
    for k in ("system","vendors","handoff","work","out","report"):p.add_argument("--"+k,type=P,required=True)
    a=p.parse_args()
    a.work.mkdir();a.out.mkdir();a.report.mkdir(exist_ok=True)
    req(sha(a.system)==SYSTEM_SHA,"Unexpected system")
    replacement=a.handoff/"component-patch/compatibility_matrix.device.xml"
    req(sha(replacement)==NEW,"Unexpected matrix")
    handoff=json.loads((a.handoff/"prebuild-manifest.json").read_text())
    req(handoff["images_generated"] is False and handoff["flash_approved"] is False and handoff["security_modified"] is False,"Unexpected handoff status")
    req(len(handoff["changes"])==1 and handoff["changes"][0]["target"]=="/"+TARGET,"Unexpected change set")
    for m,h in VENDORS.items():
        f=a.vendors/f"SM-A556{m}-vendor-OFFLINE.erofs"
        req(sha(f)==h,"Unexpected vendor "+m)
        subprocess.run(["fsck.erofs",str(f)],check=True)
    src=a.work/"source";dst=a.work/"result";partial=a.work/"system.partial"
    mount(a.system,src)
    try:
        original=capture(src)
        req(TARGET in original and original[TARGET]["kind"]=="file" and original[TARGET]["sha256"]==OLD,"Unexpected original matrix")
        req((src/TARGET).stat().st_nlink==1,"Matrix has hardlinks")
        print("Original filesystem entries:",len(original),flush=True)
        with subprocess.Popen(["mkfs.erofs","-zlz4hc","-C65536","--tar=f",str(partial)],stdin=subprocess.PIPE) as proc:
            with tarfile.open(fileobj=proc.stdin,mode="w|",format=tarfile.PAX_FORMAT,encoding="utf-8",errors="surrogateescape") as tar:
                emit(tar,src,original,replacement.read_bytes())
            proc.stdin.close()
            req(proc.wait()==0,"EROFS rebuild failed")
    finally:unmount(src)
    subprocess.run(["fsck.erofs",str(partial)],check=True)
    mount(partial,dst)
    try:
        actual=capture(dst)
        expected=original
        expected[TARGET]=dict(expected[TARGET],sha256=NEW,size=replacement.stat().st_size)
        missing=sorted(expected.keys()-actual.keys());extra=sorted(actual.keys()-expected.keys())
        changed=[k for k in sorted(expected.keys()&actual.keys()) if expected[k]!=actual[k]]
        diff={"missing":missing,"extra":extra,"different":[{"path":k,"fields":[f for f in sorted(expected[k].keys()|actual[k].keys()) if expected[k].get(f)!=actual[k].get(f)]} for k in changed]}
        (a.report/"filesystem-diff.json").write_text(json.dumps(diff,indent=2)+"\n")
        req(not(missing or extra or changed),"Unexpected filesystem differences; see filesystem-diff.json")
        req(sha(dst/TARGET)==NEW,"Matrix readback mismatch")
        shutil.copyfile(dst/TARGET,a.report/"matrix-readback.xml")
    finally:unmount(dst)
    size=partial.stat().st_size
    req(all(size<=v for v in LIMITS.values()),"System exceeds a stock size reference")
    target=a.out/"system-OFFLINE.img";partial.rename(target)
    vendors={}
    for m,h in VENDORS.items():
        name=f"SM-A556{m}-vendor-OFFLINE.erofs"
        shutil.copyfile(a.vendors/name,a.out/name)
        req(sha(a.out/name)==h,"Vendor copy mismatch")
        vendors[m]={"file":name,"sha256":h,"bytes":(a.out/name).stat().st_size}
    report={"status":"OFFLINE_EXPERIMENT_NOT_FLASH_APPROVED","system":{"file":target.name,"sha256":sha(target),"bytes":size,"source_sha256":SYSTEM_SHA,"verified_entries":len(actual),"only_content_change":"/"+TARGET,"matrix_sha256":NEW},"vendors":vendors,"stock_system_size_references":LIMITS,"vintf_remaining_snapshot_divergences":8,"runtime_validated":False,"flash_approved":False,"limitations":["Stock size references are not measured device partition allocations.","VINTF remains incompatible in prior snapshot; this is not a functional Bluetooth or SysInput fix.","No boot, ODM, security policy, signature or trusted module changes. No installation package or signing step."]}
    (a.report/"build-manifest.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()
