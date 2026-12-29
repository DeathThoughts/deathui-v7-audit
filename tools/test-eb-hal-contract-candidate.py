#!/usr/bin/env python3
"""Stage a non-flashable, two-contract VINTF experiment from verified reports."""
import copy, hashlib, json, pathlib, re, shlex, subprocess, os
import xml.etree.ElementTree as ET
P=pathlib.Path
BT="vendor.samsung.hardware.bluetooth.audio"
SI="vendor.samsung.hardware.sysinput"
M="system/etc/vintf/compatibility_matrix.device.xml"
SHA="2203bae22617bca212e9c715027d47e8d24c4df29d35224a22107ebf4156356d"
def req(ok,msg):
    if not ok: raise ValueError(msg)
def digest(b):return hashlib.sha256(b).hexdigest()
def semantic(e):
    return (e.tag,sorted(e.attrib.items()),(e.text or "").strip(),[semantic(c) for c in e])
def select(root,name):
    return [x for x in root.findall("hal") if x.findtext("name")==name]
def block(raw,name):
    parts=[m for m in re.finditer(rb"<hal\b[^>]*>.*?</hal>",raw,re.S) if ET.fromstring(m.group()).findtext("name")==name]
    req(len(parts)==1,"Expected one block: "+name)
    return parts[0]
def instances(log):
    m=re.search(r"following instances are in the device manifest but not specified in framework compatibility matrix:\s*(.*?)Suggested fix:",log,re.S|re.I)
    return set(x.strip() for x in m.group(1).splitlines() if x.strip()) if m else set()
def main():
    out=P("report");out.mkdir(exist_ok=True)
    b=P("evidence/B");e=P("evidence/E")
    docs={m:json.loads((p/"hal-contract-diff.json").read_text()) for m,p in (("B",b),("E",e))}
    raw=(b/"xml/rom"/M).read_bytes()
    req(digest(raw)==SHA and (e/"xml/rom"/M).read_bytes()==raw,"Unexpected shared matrix")
    root=ET.fromstring(raw)
    req(not select(root,BT),"BT already exists")
    req(len(select(root,SI))==1 and select(root,SI)[0].findtext("version")=="3","Unexpected SysInput contract")
    for name in (BT,SI):
        rows=[next(x for x in docs[m]["targets"] if x["hal"]==name) for m in ("B","E")]
        for field in ("stock_declarations","vendor_declarations","rom_declarations"):
            req([x["declaration"] for x in rows[0][field]]==[x["declaration"] for x in rows[1][field]],"Contract differs across models: "+name)
        req(len(rows[0]["vendor_declarations"])==1,"Unexpected vendor declaration")
        req(ET.fromstring(rows[0]["vendor_declarations"][0]["declaration"]).findtext("version")=="2","Vendor not V2")
    scan=json.loads((b/"bt-sysinput-clients.json").read_text())["results"]
    def methods(label):
        entry=next(x for x in scan[label]["matches"] if x["path"]=="framework/secinputdev-service.jar")
        return set(entry["method_references"]["classes.dex"])
    req(methods("rom")<=methods("stock"),"New SysInput method references")
    v={x["path"]:x["sha256"] for x in scan["B_vendor"]["matches"]}
    req(v=={x["path"]:x["sha256"] for x in scan["E_vendor"]["matches"]},"Vendor audio/input hashes differ")
    # Only two non-security HAL declarations. Preserve every other byte.
    si=block(raw,SI)
    req(si.group().count(b"<version>3</version>")==1,"Unexpected version syntax")
    updated=raw[:si.start()]+si.group().replace(b"<version>3</version>",b"<version>2-3</version>")+raw[si.end():]
    bt=block((b/"xml/stock"/M).read_bytes(),BT).group()
    req(semantic(ET.fromstring(bt))==semantic(ET.fromstring(block((e/"xml/stock"/M).read_bytes(),BT).group())),"Stock BT entries differ")
    closing=b"</compatibility-matrix>"
    req(updated.count(closing)==1,"Unexpected XML ending")
    updated=updated.replace(closing,b"    "+bt+b"\n"+closing)
    new=ET.fromstring(updated)
    def untouched(x):return [semantic(c) for c in x if c.tag!="hal" or c.findtext("name") not in (SI,BT)]
    req(root.attrib==new.attrib and untouched(root)==untouched(new),"Unrelated XML changed")
    req(semantic(select(new,BT)[0])==semantic(ET.fromstring(bt)),"BT entry differs from stock")
    expected=copy.deepcopy(select(root,SI)[0]);expected.find("version").text="2-3"
    req(semantic(select(new,SI)[0])==semantic(expected),"Unexpected SysInput change")
    (out/"compatibility_matrix.device.experimental.xml").write_bytes(updated)
    (out/"compatibility_matrix.device.original.xml").write_bytes(raw)
    checker=P("hosttools/bin/checkvintf").resolve()
    results={}
    for m,p in (("B",b),("E",e)):
        # Reconstruct only the actual saved XML inputs from successful image-mounted runs.
        dst=P("snapshot")/m
        import shutil
        shutil.copytree(p/"xml/rom",dst/"framework")
        shutil.copytree(p/"xml/vendor",dst/"device")
        for part in ("system","system_ext","product"):
            (dst/"framework"/part).mkdir(exist_ok=True)
        for part in ("vendor","odm","apex"):
            (dst/"device"/part).mkdir(exist_ok=True)
        # Product is shared between control and ROM for each model; saved ROM XML includes its contents if present.
        shutil.copyfile(p/f"{m}-apex-info-list.xml",dst/"device/apex/apex-info-list.xml")
        args=[str(checker),"--check-compat"]
        for part in ("system","system_ext","product"):args+=["--dirmap",f"/{part}:{(dst/'framework'/part).resolve()}"]
        for part in ("vendor","odm","apex"):args+=["--dirmap",f"/{part}:{(dst/'device'/part).resolve()}"]
        original=shlex.split((p/f"{m}-command.txt").read_text())
        for idx,val in enumerate(original):
            if val=="--property":args+=original[idx:idx+2]
        def run(label):
            proc=subprocess.run(args,capture_output=True,text=True,errors="replace")
            log=proc.stdout+"\n"+proc.stderr
            (out/f"{m}-{label}.log").write_text(log)
            return proc.returncode,instances(log)
        baseline_rc,baseline=run("snapshot-baseline")
        recorded=instances((p/f"{m}-checkvintf.log").read_text())
        req(baseline_rc==int((p/f"{m}-exit-code.txt").read_text()) and baseline==recorded and len(recorded)==10,"Snapshot did not reproduce mounted-image diagnosis: "+m)
        (dst/"framework"/M).write_bytes(updated)
        rc,remaining=run("experimental-contracts")
        removed=baseline-remaining
        req(len(removed)==2 and all(any(x.startswith(n+".") for n in (BT,SI)) for x in removed) and not (remaining-baseline),"Unexpected change in diagnostics: "+m)
        req(rc!=0 and len(remaining)==8,"Security and remaining incompatibilities must stay visible")
        results[m]={"baseline_rc":baseline_rc,"experimental_rc":rc,"removed":sorted(removed),"remaining":sorted(remaining)}
    report={"status":"TWO_CONTRACT_EXPERIMENT_ONLY_NOT_FLASHABLE","original_matrix_sha256":digest(raw),"experimental_matrix_sha256":digest(updated),"results":results,"runtime_fixed":False,"security_declarations_changed":False,"limitations":["Static method references do not prove Binder transaction or runtime ABI compatibility.","Bluetooth declaration does not fix A2DP routing; donor module still needs identification.","No full image generated or approved; remaining incompatibilities deliberately retained."]}
    (out/"experiment.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()
