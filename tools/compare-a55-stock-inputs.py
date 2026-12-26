#!/usr/bin/env python3
"""Compare small verified stock input bundles before reusing E fixes on B.
Inputs are private, locally supplied files. This does not repackage ROMs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import runpy
import zipfile

REFERENCES = runpy.run_path(str(Path(__file__).with_name("prepare-a55-target.py")))["REFERENCES"]

def sha(p):
    with p.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def load_reference(root, model, build):
    report = json.loads((root/"byi1-system-reference.json").read_text())
    if (report.get("model"),report.get("build"),report.get("status")) != (model,build,"STOCK_REFERENCE_ONLY"):
        raise ValueError("Unexpected stock model, build or report type")
    paths = {}
    for name in REFERENCES:
        record = report.get("components",{}).get(name)
        p = root/"stock-components"/name
        if not record:
            continue
        if not p.is_file() or p.is_symlink() or sha(p) != record.get("sha256"):
            raise ValueError("Stock component hash mismatch: "+name)
        paths[name] = p
    return report, paths

def xml_rows(path):
    root = ET.parse(path).getroot()
    rows = []
    def walk(node, prefix):
        key = prefix+"/"+node.tag
        rows.append((key, tuple(sorted(node.attrib.items())), (node.text or "").strip()))
        for child in node:
            walk(child,key)
    walk(root,"")
    return rows

def compare_xml(a,b):
    x,y=xml_rows(a),xml_rows(b)
    return {"same_ordered_content":x==y,
            "removed_or_changed_rows":[r for r in x if r not in y],
            "added_or_changed_rows":[r for r in y if r not in x]}

def elf_contract(p):
    result=subprocess.run(["readelf","-W","-d",str(p)],text=True,capture_output=True,check=True)
    import re
    return sorted(re.findall(r"\((NEEDED|SONAME)\).*?\[([^\]]*)\]", result.stdout))

def classify(report,paths,e):
    findings={}
    for name, expected in REFERENCES.items():
        p=paths.get(name)
        if not p:
            findings[name]={"status":"MISSING"}
            continue
        actual=sha(p)
        if actual==expected:
            findings[name]={"status":"IDENTICAL","sha256":actual}
            continue
        result={"status":"REVIEW_REQUIRED","sha256":actual,"E_sha256":expected}
        old=e/name if e else None
        if old and old.is_file():
            if old.is_symlink() or sha(old)!=expected:
                raise ValueError("Incorrect E reference: "+name)
            if name.endswith(".xml"):
                result["xml"]=compare_xml(old,p)
            elif name.endswith(".so"):
                result["elf_dynamic_dependencies"]={"B":elf_contract(p),"E":elf_contract(old)}
            elif name.endswith(".apex"):
                with zipfile.ZipFile(old) as za,zipfile.ZipFile(p) as zb:
                    result["apex_members"]={"B":sorted(zb.namelist()),"E":sorted(za.namelist())}
        findings[name]=result
    return {"status":"STOCK_COMPARISON_ONLY","model":report["model"],"build":report["build"],
            "findings":findings,"unresolved":[k for k,v in findings.items() if v["status"]!="IDENTICAL"],
            "limitations":["No automatic replacement or security change.",
                           "XML row comparison and ELF dynamic dependencies are diagnostic only.",
                           "APEX member comparison does not establish signature trust or compatibility.",
                           "No runtime or full VINTF validation."]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--byi1-reference",type=Path,required=True)
    p.add_argument("--byi4-components",type=Path)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    report, paths=load_reference(args.byi1_reference,"SM-A556B","A556BXXSABYI1")
    result=classify(report,paths,args.byi4_components)
    with args.out.open("x") as f:
        json.dump(result,f,indent=2)
        f.write("\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()
