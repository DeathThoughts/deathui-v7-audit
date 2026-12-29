#!/usr/bin/env python3
"""Offline client comparison. No device code execution, signing or HAL bypass."""
import argparse, hashlib, json, mmap, os, pathlib, re, shutil, struct, subprocess, zipfile
P=pathlib.Path
TARGET="Lvendor/samsung/hardware/sysinput/"
TERMS=(b"ISehBluetoothAudioProvider",b"vendor.samsung.hardware.bluetooth.audio",b"vendor/samsung/hardware/bluetooth/audio")
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def dex_transactions(data):
    if data[:4]!=b"dex\n":raise ValueError("not standard DEX")
    def u(o):return struct.unpack_from("<I",data,o)[0]
    def leb(o):
        v=0
        for i in range(5):
            n=data[o];o+=1;v|=(n&127)<<(7*i)
            if n<128:return v,o
        raise ValueError("invalid ULEB")
    ns,so,nt,to,np,po,nf,fo,nm,mo,nc,co=struct.unpack_from("<12I",data,56)
    def st(i):
        if i>=ns:raise ValueError("string index")
        _,o=leb(u(so+4*i))
        return data[o:data.index(0,o)].decode("utf-8","replace")
    def ty(i):return st(u(to+4*i))
    def field(i):
        c,t,n=struct.unpack_from("<HHI",data,fo+8*i)
        return ty(c),ty(t),st(n)
    def value(o,depth=0):
        if depth>20:raise ValueError("encoded value nesting")
        h=data[o];o+=1;k=h&31;n=(h>>5)+1
        if k==0x1c:
            count,o=leb(o)
            for _ in range(count):_,o=value(o,depth+1)
            return None,o
        if k==0x1d:
            _,o=leb(o);count,o=leb(o)
            for _ in range(count):_,o=leb(o);_,o=value(o,depth+1)
            return None,o
        if k in (0x1e,0x1f):return None,o
        if o+n>len(data):raise ValueError("truncated value")
        v=int.from_bytes(data[o:o+n],"little",signed=k in (0,2,4,6))
        return v,o+n
    result={}
    for i in range(nc):
        cls,_,_,_,_,_,cd,sv=struct.unpack_from("<8I",data,co+32*i)
        name=ty(cls)
        if not name.startswith(TARGET) or not cd:continue
        count,off=leb(cd)
        for _ in range(3):_,off=leb(off)
        values=[]
        if sv:
            n,o=leb(sv)
            for _ in range(n):
                v,o=value(o);values.append(v)
        index=0
        for j in range(count):
            delta,off=leb(off);_,off=leb(off);index+=delta
            owner,typ,fname=field(index)
            if fname.startswith("TRANSACTION_") and typ=="I":
                result[owner+"->"+fname]=values[j] if j<len(values) else 0
    return result
def jar_info(p):
    info={"path":str(p),"sha256":sha(p),"transactions":{}}
    with zipfile.ZipFile(p) as z:
        for i in z.infolist():
            if re.fullmatch(r"classes[0-9]*\.dex",i.filename):
                if i.file_size>128*1024**2:raise ValueError("DEX size limit")
                for k,v in dex_transactions(z.read(i)).items():
                    if k in info["transactions"] and info["transactions"][k]!=v:raise ValueError("duplicate transaction mismatch")
                    info["transactions"][k]=v
    return info
def paths(root):
    for d,ds,fs in os.walk(root,followlinks=False):
        ds[:]=sorted(n for n in ds if not (P(d)/n).is_symlink())
        for name in sorted(fs):
            p=P(d)/name
            if not p.is_symlink() and p.is_file():yield p
def elf(p):
    if p.stat().st_size<4:return None
    with p.open("rb") as f:
        if f.read(4)!=b"\x7fELF":return None
        with mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as mm:
            hits=[s.decode() for s in TERMS if mm.find(s)>=0]
    if not hits and not re.search(r"bluetooth|btservices|bt[_-]",p.name,re.I):return None
    proc=subprocess.run(["readelf","-W","-d",str(p)],capture_output=True,text=True,errors="replace",check=True)
    return {"sha256":sha(p),"references":hits,"needed":re.findall(r"\(NEEDED\).*?\[(.*?)\]",proc.stdout)}
def scan_tree(root,work,label,depth=0):
    rows=[];errors=[];coverage={"apex":0,"apk_native":0,"elf_candidates":0}
    for p in paths(root):
        rel=str(p.relative_to(root))
        try:
            if p.suffix in (".so","") and (p.suffix==".so" or "/bin/" in "/"+rel):
                coverage["elf_candidates"]+=1
                result=elf(p)
                if result:rows.append({"path":rel,**result})
            elif p.suffix==".apk":
                with zipfile.ZipFile(p) as z:
                    for i in z.infolist():
                        if not re.fullmatch(r"lib/[^/]+/[^/]+\.so",i.filename):continue
                        coverage["apk_native"]+=1
                        if i.file_size>256*1024**2:raise ValueError("APK native entry too large")
                        tmp=work/"apk-lib.so"
                        with z.open(i) as src,tmp.open("wb") as dst:shutil.copyfileobj(src,dst)
                        result=elf(tmp)
                        if result:rows.append({"path":rel+"!/"+i.filename,**result})
                        tmp.unlink()
            elif p.suffix in (".apex",".capex") and depth==0:
                coverage["apex"]+=1
                payload=work/"payload.img";inner=work/"original.apex";mount=work/"root";mount.mkdir(exist_ok=True)
                try:
                    with zipfile.ZipFile(p) as z:
                        if p.suffix==".capex":
                            i=z.getinfo("original_apex")
                            if i.file_size>1024**3:raise ValueError("APEX size limit")
                            with z.open(i) as src,inner.open("wb") as dst:shutil.copyfileobj(src,dst)
                    with zipfile.ZipFile(inner if p.suffix==".capex" else p) as z:
                        i=z.getinfo("apex_payload.img")
                        if i.file_size>1024**3:raise ValueError("payload size limit")
                        with z.open(i) as src,payload.open("wb") as dst:shutil.copyfileobj(src,dst)
                    fs=subprocess.check_output(["blkid","-p","-s","TYPE","-o","value",str(payload)],text=True).strip()
                    if fs not in ("ext4","erofs"):raise ValueError("unsupported APEX filesystem "+fs)
                    opts="loop,ro,nodev,nosuid,noexec"+(",noload" if fs=="ext4" else "")
                    subprocess.run(["mount","-t",fs,"-o",opts,str(payload),str(mount)],check=True)
                    try:
                        sub=scan_tree(mount,work,label,depth+1)
                        rows.extend({"path":rel+"!/"+x["path"],**{k:v for k,v in x.items() if k!="path"}} for x in sub["matches"])
                        errors.extend({"path":rel+"!/"+x["path"],"error":x["error"]} for x in sub["errors"])
                        for k,v in sub["coverage"].items():coverage[k]+=v
                    finally:subprocess.run(["umount",str(mount)],check=True)
                finally:
                    if not os.path.ismount(mount):
                        payload.unlink(missing_ok=True);inner.unlink(missing_ok=True)
        except (OSError,ValueError,KeyError,zipfile.BadZipFile,subprocess.CalledProcessError) as ex:
            errors.append({"path":rel,"error":str(ex)})
            if (work/"root").is_mount():raise
    print(label,coverage,"matches",len(rows),"errors",len(errors),flush=True)
    return {"matches":rows,"errors":errors,"coverage":coverage}
def main():
    p=argparse.ArgumentParser();p.add_argument("--stock",type=P,required=True);p.add_argument("--rom",type=P,required=True);p.add_argument("--product",type=P,required=True);p.add_argument("--out",type=P,required=True);a=p.parse_args()
    a.out.mkdir(exist_ok=True)
    stock=jar_info(a.stock/"framework/secinputdev-service.jar")
    rom=jar_info(a.rom/"framework/secinputdev-service.jar")
    common=stock["transactions"].keys() & rom["transactions"].keys()
    sysinput={"stock":stock,"rom":rom,"common_count":len(common),"changed_ids":{k:[stock["transactions"][k],rom["transactions"][k]] for k in sorted(common) if stock["transactions"][k]!=rom["transactions"][k]},"rom_only":sorted(rom["transactions"].keys()-stock["transactions"].keys()),"stock_only":sorted(stock["transactions"].keys()-rom["transactions"].keys())}
    work=P("client-scan-work").resolve();work.mkdir(exist_ok=True)
    scans={k:scan_tree(v,work,k) for k,v in (("stock",a.stock),("rom",a.rom),("stock_product",a.product))}
    report={"status":"STATIC_CLIENT_ANALYSIS_ONLY","sysinput":sysinput,"bluetooth":scans,"runtime_verified":False,"release_gate":"BLOCKED","limitations":["Transaction constants are not parcel layout or native server dispatch proof.","ELF reference/dependency scan is not proof of runtime linker namespace or audio routing.","No trusted module replacement or signing change."]}
    (a.out/"client-compatibility.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"sysinput_common":len(common),"changed_ids":sysinput["changed_ids"],"rom_only":sysinput["rom_only"],"bluetooth_candidates":{k:[x["path"] for x in v["matches"] if x["references"]] for k,v in scans.items()}},indent=2))
if __name__=="__main__":main()
