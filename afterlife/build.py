#!/usr/bin/env python3
"""Build the Afterlife dex payloads from the frozen Beta 1 binaries.

This is the whole code side of Afterlife in one place, so CI (and anyone) can
reproduce it from the repository. It does NOT touch an image or a phone; it only
turns our Java under java/ into:

  * edited framework.jar / services.jar / knoxsdk.jar  (the hook rules applied)
  * one hook dex                                        (the hook classes)
  * one page dex                                        (the Settings page)

and then checks that every class, method and field the new code refers to really
exists in the frozen binaries. Nothing Samsung ever enters the repo: the originals
are extracted from the pinned Beta 1 image at build time and passed in with
--originals; the hook rules name Samsung methods by signature only (hooks.txt).

Inputs (all from outside the repo):
  --originals DIR   extracted jars/apks, named as the image stores them:
                      framework__framework.jar, framework__services.jar,
                      framework__knoxsdk.jar, priv-app__SecSettings__SecSettings.apk
  --tools DIR       r8.jar plus the smali/baksmali/dexlib2 jars Dex.java needs
  --core DIR        core-oj.jar and core-libart.jar (the ART boot jars)
  --out DIR         where the outputs and the compiled tool go

Usage:
  build.py --originals O --tools T --core C --out OUT [--hooks] [--page]
  (with neither --hooks nor --page, does both)
"""

import argparse
import glob
import hashlib
import os
import re
import subprocess
import sys
import zipfile

REPO = os.path.dirname(os.path.abspath(__file__))
ASM_EXPORT = "--add-exports=java.base/jdk.internal.org.objectweb.asm=ALL-UNNAMED"

ORIG_NAMES = {
    "framework": "framework__framework.jar",
    "services": "framework__services.jar",
    "knoxsdk": "framework__knoxsdk.jar",
    "secsettings": "priv-app__SecSettings__SecSettings.apk",
}


def run(cmd, **kw):
    print("   $", " ".join(str(c) for c in cmd[:6]), "…" if len(cmd) > 6 else "")
    env = dict(os.environ)
    env.pop("JAVA_TOOL_OPTIONS", None)
    env.pop("_JAVA_OPTIONS", None)
    subprocess.run([str(c) for c in cmd], check=True, env=env, **kw)


def tool_cp(tools):
    jars = [j for j in sorted(glob.glob(os.path.join(tools, "*.jar")))
            if os.path.basename(j) != "r8.jar"]
    return ":".join(jars)


def compile_tool(tools, out):
    toolc = os.path.join(out, "toolc")
    os.makedirs(toolc, exist_ok=True)
    src = os.path.join(REPO, "tool", "Dex.java")
    run(["javac", ASM_EXPORT, "-nowarn", "-cp", tool_cp(tools), "-d", toolc, src])
    return toolc


def dex(toolc, tools, args):
    cp = toolc + ":" + tool_cp(tools)
    run(["java", "-Xmx6g", ASM_EXPORT, "-cp", cp, "Dex"] + list(args))


def d8(tools, core, libs, classes_dir, out_dir):
    r8 = os.path.join(tools, "r8.jar")
    cls = _find(classes_dir, ".class")
    cmd = ["java", "-cp", r8, "com.android.tools.r8.D8", "--min-api", "36", "--release"]
    for lib in libs + [os.path.join(core, "core-oj.jar"), os.path.join(core, "core-libart.jar")]:
        cmd += ["--lib", lib]
    cmd += ["--output", out_dir] + cls
    run(cmd)


def _find(root, ext):
    hits = []
    for dp, _, fns in os.walk(root):
        hits += [os.path.join(dp, f) for f in fns if f.endswith(ext)]
    return sorted(hits)


def _javac(classpath, out_dir, sources, sourcepath_roots=None):
    os.makedirs(out_dir, exist_ok=True)
    cmd = ["javac", "-nowarn", "-Xlint:none", "--release", "17", "-cp", classpath, "-d", out_dir]
    cmd += sources
    run(cmd)


def build_hooks(toolc, tools, core, originals, out):
    print("== hooks: stubs -> javac -> D8 -> edit jars -> check")
    fw = os.path.join(originals, ORIG_NAMES["framework"])
    svc = os.path.join(originals, ORIG_NAMES["services"])
    knox = os.path.join(originals, ORIG_NAMES["knoxsdk"])
    rules = os.path.join(REPO, "hooks.txt")
    o = os.path.join(out, "hooks")
    os.makedirs(o, exist_ok=True)
    stubs = os.path.join(o, "stubs-all.jar")
    dex(toolc, tools, ["stubs", stubs, rules, fw, svc, knox])
    srcs = []
    for grp in ("framework", "services", "knoxsdk"):
        srcs += _find(os.path.join(REPO, "java", grp), ".java")
    classes = os.path.join(o, "classes")
    _javac(stubs, classes, srcs)
    hookdex = os.path.join(o, "hookdex")
    os.makedirs(hookdex, exist_ok=True)
    d8(tools, core, [stubs], classes, hookdex)
    outfw, outsvc, outknox = (os.path.join(o, d) for d in ("fw", "svc", "knox"))
    for d in (outfw, outsvc, outknox):
        os.makedirs(d, exist_ok=True)
    dex(toolc, tools, ["edit", rules, "framework.jar", fw, outfw])
    dex(toolc, tools, ["edit", rules, "services.jar", svc, outsvc])
    dex(toolc, tools, ["edit", rules, "knoxsdk.jar", knox, outknox])
    coj = os.path.join(core, "core-oj.jar")
    cla = os.path.join(core, "core-libart.jar")
    dex(toolc, tools, ["check", hookdex, "--", outfw, outsvc, outknox, fw, svc, knox, coj, cla])
    print("== hooks OK ->", o)


def build_page(toolc, tools, core, originals, out):
    print("== page: framework stubs -> javac (hand stubs + page) -> D8 -> check")
    fw = os.path.join(originals, ORIG_NAMES["framework"])
    sec = os.path.join(originals, ORIG_NAMES["secsettings"])
    rules = os.path.join(REPO, "page-rules.txt")
    o = os.path.join(out, "page")
    os.makedirs(o, exist_ok=True)
    fwstubs = os.path.join(o, "fwstubs.jar")
    dex(toolc, tools, ["stubs", fwstubs, rules, fw])
    srcs = _find(os.path.join(REPO, "stubs"), ".java") + _find(os.path.join(REPO, "java", "settings"), ".java")
    classes = os.path.join(o, "classes")
    _javac(fwstubs, classes, srcs)
    pagedex = os.path.join(o, "dex")
    os.makedirs(pagedex, exist_ok=True)
    # only our page classes go into the dex, never the compile-only stubs
    d8(tools, core, [fwstubs], os.path.join(classes, "com", "deathui", "afterlife", "settings"), pagedex)
    coj = os.path.join(core, "core-oj.jar")
    cla = os.path.join(core, "core-libart.jar")
    dex(toolc, tools, ["check", pagedex, "--", sec, fw, coj, cla])
    print("== page OK ->", o)
    return classes, pagedex


def build_apphooks(toolc, tools, core, originals, out, page_classes, pagedex):
    """Hooks that live inside SecSettings.apk. Their classes land in the added dex next to the
    page and reach the toggle through the page's Toggles, so no framework dependency."""
    print("== apphooks: SecSettings stubs -> javac -> D8 -> edit SecSettings -> check")
    fw = os.path.join(originals, ORIG_NAMES["framework"])
    sec = os.path.join(originals, ORIG_NAMES["secsettings"])
    rules = os.path.join(REPO, "apphooks.txt")
    o = os.path.join(out, "apphooks")
    os.makedirs(o, exist_ok=True)
    stubs = os.path.join(o, "secstubs.jar")
    dex(toolc, tools, ["stubs", stubs, rules, sec, fw])
    srcs = _find(os.path.join(REPO, "java", "apphooks"), ".java")
    classes = os.path.join(o, "classes")
    _javac(stubs + ":" + page_classes, classes, srcs)
    appdex = os.path.join(o, "dex")
    os.makedirs(appdex, exist_ok=True)
    d8(tools, core, [stubs, page_classes], classes, appdex)
    outsec = os.path.join(o, "sec")
    os.makedirs(outsec, exist_ok=True)
    dex(toolc, tools, ["edit", rules, "SecSettings.apk", sec, outsec])
    coj = os.path.join(core, "core-oj.jar")
    cla = os.path.join(core, "core-libart.jar")
    # BatteryHook's refs: Context (framework), Toggles (page dex), BatteryInfoUtils.real$ (edited sec)
    dex(toolc, tools, ["check", appdex, "--", outsec, sec, fw, coj, cla, pagedex])
    print("== apphooks OK ->", o)


def _slot_num(name):
    """The N of 'classesN.dex' (classes.dex is 1), or None if the name is not a dex slot."""
    m = re.fullmatch(r"classes(\d*)\.dex", name)
    return None if not m else (1 if m.group(1) == "" else int(m.group(1)))


def _merge_plan(orig_names, edited, extra):
    """Return (replace, add) for apk.repack, keeping classesN.dex contiguous with no gap.

    An edited dex whose name is already in the jar replaces it; a new one (an overflow dex the
    rewrite split off — services.jar's single dex becomes two once the hook calls are added) is
    added. The extra blobs (the hook dex, the page and app-hook dexes) take the next free slots.
    """
    names = set(orig_names)
    replace = {n: b for n, b in edited.items() if n in names}
    add = [(n, b) for n, b in edited.items() if n not in names]
    occupied = {_slot_num(n) for n in names if _slot_num(n)} | {_slot_num(n) for n in edited}
    top = max(occupied)
    if sorted(occupied) != list(range(1, top + 1)):
        raise ValueError(f"dex slots not contiguous after edits: {sorted(occupied)}")
    for i, blob in enumerate(extra, 1):
        add.append((f"classes{top + i}.dex", blob))
    return replace, add


def assemble(originals, out, asmdir):
    """Produce the four final files from the frozen originals and the dexes build produced.

    framework.jar keeps its edited classes6.dex and gains the hook dex (all hook classes, reached
    across the boot classpath by services.jar and knoxsdk.jar too). services.jar and knoxsdk.jar
    keep their edited dexes. SecSettings.apk keeps its edited classes3.dex and gains the page dex
    and the app-hook dex, and its platform certificate must read back unchanged.
    """
    sys.path.insert(0, REPO)  # -I/-P keeps the script dir off sys.path, so add it for apk
    import apk  # noqa: E402
    os.makedirs(asmdir, exist_ok=True)
    H, P, A = (os.path.join(out, d) for d in ("hooks", "page", "apphooks"))
    rd = lambda p: open(p, "rb").read()  # noqa: E731
    edited = lambda d: {os.path.basename(p): rd(p)  # noqa: E731
                        for p in sorted(glob.glob(os.path.join(d, "classes*.dex")))}
    names = lambda p: zipfile.ZipFile(p).namelist()  # noqa: E731

    # key, output name, dir of edited dexes, extra dexes to append, is_apk
    jobs = [
        ("framework", "framework.jar", os.path.join(H, "fw"), [os.path.join(H, "hookdex", "classes.dex")], False),
        ("services", "services.jar", os.path.join(H, "svc"), [], False),
        ("knoxsdk", "knoxsdk.jar", os.path.join(H, "knox"), [], False),
        ("secsettings", "SecSettings.apk", os.path.join(A, "sec"),
         [os.path.join(P, "dex", "classes.dex"), os.path.join(A, "dex", "classes.dex")], True),
    ]
    added = {}
    for key, outname, editdir, extra, is_apk in jobs:
        src, dst = os.path.join(originals, ORIG_NAMES[key]), os.path.join(asmdir, outname)
        replace, add = _merge_plan(names(src), edited(editdir), [rd(p) for p in extra])
        apk.repack(src, dst, replace=replace, add=add, is_apk=is_apk)
        added[outname] = sorted([n for n, _ in add], key=lambda n: _slot_num(n) or 0)

    def cert(path):
        d = rd(path)
        found = apk.find_sig_block(d, apk.find_eocd(d)[3])
        return hashlib.sha256(apk.signer_certificate(d[found[0]:found[1]])).hexdigest() if found else None
    sec = os.path.join(originals, ORIG_NAMES["secsettings"])
    before, after = cert(sec), cert(os.path.join(asmdir, "SecSettings.apk"))
    if before != after:
        raise ValueError(f"SecSettings.apk certificate changed: {before} -> {after}")
    print(f"== assemble OK -> {asmdir}; added per file {added}; SecSettings cert {after[:16]}… unchanged")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--originals", required=True)
    ap.add_argument("--tools", required=True)
    ap.add_argument("--core", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--hooks", action="store_true")
    ap.add_argument("--page", action="store_true")
    ap.add_argument("--assemble", metavar="DIR", help="assemble the four final files from --out into DIR")
    a = ap.parse_args()
    both = not (a.hooks or a.page or a.assemble)
    os.makedirs(a.out, exist_ok=True)
    if a.hooks or a.page or both:
        toolc = compile_tool(a.tools, a.out)
    if a.hooks or both:
        build_hooks(toolc, a.tools, a.core, a.originals, a.out)
    if a.page or both:
        page_classes, pagedex = build_page(toolc, a.tools, a.core, a.originals, a.out)
        build_apphooks(toolc, a.tools, a.core, a.originals, a.out, page_classes, pagedex)
    if a.assemble:
        assemble(a.originals, a.out, a.assemble)
    print("== build.py done")


if __name__ == "__main__":
    sys.exit(main())
