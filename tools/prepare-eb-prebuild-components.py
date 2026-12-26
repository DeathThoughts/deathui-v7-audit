#!/usr/bin/env python3
"""Final pre-build component preparation, not a firmware builder.
Only read mounted inputs. Export a hash-pinned non-security XML patch and evidence.
"""
import argparse, difflib, hashlib, json, mmap, os, pathlib, re, shutil, subprocess, tempfile, zipfile
import xml.etree.ElementTree as ET
P=pathlib.Path
M="etc/vintf/compatibility_matrix.device.xml"
OLD="2203bae22617bca212e9c715027d47e8d24c4df29d35224a22107ebf4156356d"
NEW="23072a8d74102cc340d1302165a4fc65d5b88cb83cf91814eb58465bcdf8e987"
JNI={"stock":"c9da166df4076767835eedf9356a56f68acd5b2a292871b0297c4fb6e4851164","rom":"e1fe357b009a6b4b7bdc01546016a7269043af8c770dd8af680e761a5c733a2e"}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def run(*args):
    return subprocess.check_output([str(x) for x in args],text=True,errors="replace",stderr=subprocess.STDOUT)
def paths(root):
    for d,ds,fs in os.walk(root,followlinks=False):
        ds[:]=sorted(n for n in ds if not (P(d)/n).is_symlink())
        for n in sorted(fs):
            p=P(d)/n
            if p.is_file() and not p.is_symlink():yield p
def elf(p):
    d=run("readelf","-W","-d",p)
    symbols=run("readelf","-W","--dyn-syms",p)
    defined=set();undefined=set()
    for line in symbols.splitlines():
        f=line.split()
        if len(f)<8 or not re.fullmatch(r"\d+:",f[0]):continue
        if f[4] not in ("GLOBAL","WEAK","UNIQUE"):continue
        if f[6]=="UND":
            if f[4]!="WEAK":undefined.add(f[7])
        elif f[5] in ("DEFAULT","PROTECTED"):defined.add(f[7])
    return {"sha256":sha(p),"needed":re.findall(r"\(NEEDED\).*?\[(.*?)\]",d),"soname":re.findall(r"\(SONAME\).*?\[(.*?)\]",d),"defined":sorted(defined),"undefined":sorted(undefined)}
def module(p,dest):
    # Detect compressed content by ZIP members, not by filename.
    with zipfile.ZipFile(p) as outer:
        if "original_apex" in outer.namelist():
            i=outer.getinfo("original_apex");require(i.file_size<=1024**3,"APEX size limit")
            with outer.open(i) as src,(dest/"inner.apex").open("xb") as dst:shutil.copyfileobj(src,dst)
            source=dest/"inner.apex"
        else:source=p
    with zipfile.ZipFile(source) as z:
        i=z.getinfo("apex_payload.img");require(i.file_size<=1024**3,"APEX payload size limit")
        with z.open(i) as src,(dest/"payload.img").open("xb") as dst:shutil.copyfileobj(src,dst)
    fs=run("blkid","-p","-s","TYPE","-o","value",dest/"payload.img").strip()
    require(fs in ("ext4","erofs"),"Unknown filesystem "+fs)
    root=dest/"root";root.mkdir()
    opts="loop,ro,nodev,nosuid,noexec"+(",noload" if fs=="ext4" else "")
    subprocess.run(["mount","-t",fs,"-o",opts,str(dest/"payload.img"),str(root)],check=True)
    return root
def names(s):
    return {x.split("@",1)[0] for x in s}
def inspect_bt(a):
    res={}
    for label,base,filename in (("stock",a.stock,"com.android.btservices.apex"),("rom",a.rom,"com.android.bt.apex")):
        p=base/"apex"/filename
        with tempfile.TemporaryDirectory(prefix="bt-component-") as d:
            root=module(p,P(d))
            try:
                jni=root/"lib64/libbluetooth_jni.so"
                require(sha(jni)==JNI[label],"JNI source mismatch")
                info=elf(jni)
                providers={}
                for lib in info["needed"]:
                    candidates=[]
                    for tag,r in (("module",root),("system",base),("product",a.product),("B_vendor",a.bvendor),("E_vendor",a.evendor)):
                        for q in (r/"lib64"/lib,r/"lib64/hw"/lib,r/"system_ext/lib64"/lib):
                            if q.is_file() and not q.is_symlink():
                                x=elf(q);candidates.append({"partition":tag,"path":str(q),"sha256":x["sha256"],"needed":x["needed"],"exports_matching_jni":len(names(x["defined"])&names(info["undefined"]))})
                    providers[lib]=candidates
                # Record module declarations, never copy or re-sign APEX.
                configs={}
                for name in ("apex_manifest.json","etc/linker.config.json","etc/linker.config.pb"):
                    q=root/name
                    if q.is_file() and not q.is_symlink():configs[name]={"sha256":sha(q),"bytes":q.stat().st_size}
                res[label]={"module":filename,"module_sha256":sha(p),"jni":info,"providers":providers,"module_configs":configs}
            finally:subprocess.run(["umount",str(root)],check=True)
    x,y=res["stock"]["jni"],res["rom"]["jni"]
    return {"modules":res,"added_needed":sorted(set(y["needed"])-set(x["needed"])),"removed_needed":sorted(set(x["needed"])-set(y["needed"])),"new_strong_imports":sorted(set(y["undefined"])-set(x["undefined"])),"missing_direct_provider_in_scoped_paths":[k for k,v in res["rom"]["providers"].items() if not v],"limitations":["Candidate provider paths are not runtime linker namespaces. Platform APEX dependencies outside the Bluetooth module are not resolved here.","Symbol comparison does not establish C++ ABI or audio routing. Keep original signed module."]}
def normalize(s):
    # Ignore debug-only directives; retain opcodes, registers, types,
    # invoke signatures, constants and branch targets.
    lines=[]
    for line in s.splitlines():
        line=line.strip()
        if not line or line.startswith("#") or re.match(r"\.(line|source|local|end local|restart local|prologue|epilogue)(\s|$)",line):continue
        lines.append(line)
    # Canonicalize branch labels in encounter order, without changing operands.
    ids={}
    def label(m):
        s=m.group();return ids.setdefault(s,":L"+str(len(ids)))
    return "\n".join(re.sub(r"(?<![\w;])\:(?:cond|goto|try_start|try_end|catch|catchall|pswitch|sswitch|array)[\w_]*",label,line) for line in lines)
def disasm(jar,tool,dest):
    dest.mkdir()
    with zipfile.ZipFile(jar) as z:
        for i in z.infolist():
            if not re.fullmatch(r"classes[0-9]*\.dex",i.filename):continue
            require(i.file_size<=128*1024**2,"oversize DEX")
            dex=dest/i.filename;dex.write_bytes(z.read(i))
            target=dest/(i.filename+".smali")
            subprocess.run(["java","-cp",str(tool),"com.android.tools.smali.baksmali.Main","disassemble","-o",str(target),str(dex)],check=True)
            dex.unlink()
    records={}
    for p in dest.glob("*.smali/vendor/samsung/hardware/sysinput/**/*.smali"):
        text=p.read_text();cl=re.search(r"(?m)^\.class .* (L[^;]+;)$",text)
        if not cl:continue
        for m in re.finditer(r"(?ms)^\.method ([^\n]+)\n(.*?)^\.end method",text):
            signature=m.group(1).split()[-1]
            key=cl.group(1)+"->"+signature
            require(key not in records,"duplicate method "+key)
            records[key]=normalize(m.group(2))
    require(records,"No SysInput classes disassembled")
    return records
def inspect_sysinput(a):
    with tempfile.TemporaryDirectory(prefix="sysinput-") as d:
        stock=disasm(a.stock/"framework/secinputdev-service.jar",a.smali,P(d)/"stock")
        rom=disasm(a.rom/"framework/secinputdev-service.jar",a.smali,P(d)/"rom")
        common=stock.keys()&rom.keys()
        changed=sorted(k for k in common if stock[k]!=rom[k])
        # Focus on public interface proxy, stub dispatch and parcelable serialization.
        wire=lambda k:("Parcel;" in k or "$Stub$Proxy;" in k or "->onTransact(" in k)
        return {"stock_methods":len(stock),"rom_methods":len(rom),"common":len(common),"equal_normalized":len(common)-len(changed),"changed":changed,"changed_wire_methods":[k for k in changed if wire(k)],"stock_only":sorted(stock.keys()-rom.keys()),"rom_only":sorted(rom.keys()-stock.keys()),"limitations":["Normalized textual bytecode equality is stronger than transaction ID equality but does not prove hardware behavior. No jar replacement."]}
def remaining(a):
    report={}
    for label in ("B","E"):
        rows=json.loads((a.evidence/label/"hal-contract-diff.json").read_text())["targets"]
        report[label]={}
        for row in rows:
            name=row["hal"]
            if name.endswith(("khdm","blockchain","iccc","kg","payment")):
                report[label][name]={"decision":"KEEP_UNCHANGED","reason":"Security/payment compatibility requires supported vendor/framework contracts; no bypass or modification."}
            elif name.endswith(("audio","gnss","snap")) and name!="vendor.samsung.hardware.bluetooth.audio":
                report[label][name]={"decision":"KEEP_UNCHANGED_PENDING_RUNTIME","reason":"Also observed in reconstructed stock control; no isolated port-specific fix demonstrated.","stock_declarations":row["stock_declarations"],"rom_declarations":row["rom_declarations"],"vendor_declarations":row["vendor_declarations"]}
            else:
                report[label][name]={"decision":"STAGE_TESTED_MATRIX_ONLY"}
    return report
def stage(a,bt,si,rem):
    src=a.rom/M;dst=a.matrix/"compatibility_matrix.device.experimental.xml"
    require(sha(src)==OLD and sha(dst)==NEW,"matrix pin mismatch")
    def other(p):
        root=ET.parse(p).getroot()
        return root.attrib,[ET.tostring(x,encoding="unicode").strip() for x in root if x.findtext("name") not in ("vendor.samsung.hardware.bluetooth.audio","vendor.samsung.hardware.sysinput")]
    require(other(src)==other(dst),"Unrelated declarations changed")
    patch=a.out/"component-patch";patch.mkdir(exist_ok=True)
    shutil.copyfile(dst,patch/"compatibility_matrix.device.xml")
    (patch/"matrix.diff").write_text("".join(difflib.unified_diff(src.read_text().splitlines(True),dst.read_text().splitlines(True),fromfile="original/"+M,tofile="experimental/"+M)))
    result={"status":"PREBUILD_COMPONENTS_ONLY","images_generated":False,"flash_approved":False,"security_modified":False,"changes":[{"target":"/system/"+M,"input_sha256":OLD,"output_sha256":NEW,"source":"component-patch/compatibility_matrix.device.xml","test":"49558078172"}],"bluetooth":bt,"sysinput":si,"remaining_hal":rem,"release_blockers":["Eight VINTF divergences remain in the experimental snapshot.","Bluetooth runtime audio routing and SysInput service behavior untested.","No supported security HAL migration supplied; retained unchanged."],"next":"Separate explicit build request; no image builder in this workflow."}
    (a.out/"prebuild-manifest.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps({"status":result["status"],"added_bt_dependencies":bt["added_needed"],"unresolved_direct_paths":bt["missing_direct_provider_in_scoped_paths"],"sysinput_common":si["common"],"sysinput_changed_wire_methods":si["changed_wire_methods"],"images_generated":False,"flash_approved":False},indent=2))
def main():
    p=argparse.ArgumentParser()
    for key in ("stock","rom","product","bvendor","evendor","evidence","matrix","smali","out"):p.add_argument("--"+key,type=P,required=True)
    a=p.parse_args()
    a.out.mkdir(exist_ok=True)
    bt=inspect_bt(a)
    (a.out/"bluetooth-abi.json").write_text(json.dumps(bt,indent=2)+"\n")
    si=inspect_sysinput(a)
    (a.out/"sysinput-bytecode.json").write_text(json.dumps(si,indent=2)+"\n")
    rem=remaining(a)
    (a.out/"remaining-hal.json").write_text(json.dumps(rem,indent=2)+"\n")
    stage(a,bt,si,rem)
if __name__=="__main__":main()
