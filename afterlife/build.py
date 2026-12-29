#!/usr/bin/env python3
"""Build the Afterlife dex payloads from the frozen Beta 1 binaries.

This is the whole code side of Afterlife in one place, so CI (and anyone) can
reproduce it from the repository. It does NOT touch an image or a phone; it only
turns our Java under java/ into:

  * edited framework.jar / services.jar / knoxsdk.jar  (hooks.txt applied)
  * edited SecSettings.apk / MultiSoundSetting.apk      (apphooks.txt applied)
  * the dexes of our own classes: framework hooks, Settings page, app hooks

and then checks that every class, method and field the new code refers to really
exists in the frozen binaries, and that every hook the edited code calls exists in
ours. Nothing Samsung ever enters the repo: the originals are extracted from the
pinned Beta 1 image at build time and passed in with --originals; the hook rules
name Samsung methods by signature only.

Inputs (all from outside the repo, all pinned in pins.json):
  --originals DIR   the jars and apks of the image, from extract.py
  --core DIR        core-oj.jar and core-libart.jar (the Java library) and framework-connectivity.jar, from extract.py
  --tools DIR       r8 and the smali jars that Dex.java needs, from fetch_tools.py
  --out DIR         where the outputs and the compiled tool go

Usage:
  build.py --originals O --tools T --core C --out OUT [--hooks] [--page] [--assemble DIR]
  (--hooks or --page builds only that part; --assemble puts the finished files into DIR, and
  alone it uses what OUT has from before)
"""

import argparse
import glob
import hashlib
import os
import re
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

REPO = os.path.dirname(os.path.abspath(__file__))
ASM_EXPORT = "--add-exports=java.base/jdk.internal.org.objectweb.asm=ALL-UNNAMED"

ORIG_NAMES = {
    "framework": "framework__framework.jar",
    "services": "framework__services.jar",
    "knoxsdk": "framework__knoxsdk.jar",
    "secsettings": "priv-app__SecSettings__SecSettings.apk",
    "multisound": "priv-app__MultiSoundSetting__MultiSoundSetting.apk",
}


def together(*steps):
    """Run steps that do not need each other at the same time. The first one that fails stops the build."""
    with ThreadPoolExecutor(len(steps)) as pool:
        return [step.result() for step in [pool.submit(step) for step in steps]]


def run(cmd, **kw):
    env = dict(os.environ)
    env.pop("JAVA_TOOL_OPTIONS", None)
    env.pop("_JAVA_OPTIONS", None)
    subprocess.run([str(c) for c in cmd], check=True, env=env, **kw)


def r8_jar(tools):
    [jar] = glob.glob(os.path.join(tools, "r8-*.jar"))
    return jar


def tool_cp(tools):
    return ":".join(sorted(set(glob.glob(os.path.join(tools, "*.jar"))) - {r8_jar(tools)}))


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
    cls = _find(classes_dir, ".class")
    cmd = ["java", "-cp", r8_jar(tools), "com.android.tools.r8.D8", "--min-api", "36", "--release"]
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
    """The hooks of the three jars, in two dexes, because Android loads the jars in two places.

    framework.jar and knoxsdk.jar are on the boot class path. A class there sees the other classes there and nothing
    else, so a hook in it that names a class of services.jar dies with NoClassDefFoundError. The hooks of services.jar
    live in services.jar itself. The check looks at each side with what that side can see.
    """
    print("== hooks: stubs -> javac -> D8 -> edit jars -> check")
    fw = os.path.join(originals, ORIG_NAMES["framework"])
    svc = os.path.join(originals, ORIG_NAMES["services"])
    knox = os.path.join(originals, ORIG_NAMES["knoxsdk"])
    rules = os.path.join(REPO, "hooks.txt")
    o = os.path.join(out, "hooks")
    os.makedirs(o, exist_ok=True)
    stubs = os.path.join(o, "stubs-all.jar")
    dex(toolc, tools, ["stubs", stubs, rules, fw, svc, knox])
    boot, server, bootdex, serverdex, outfw, outsvc, outknox = (
        os.path.join(o, d) for d in ("classes-boot", "classes-server", "dex-boot", "dex-server", "fw", "svc", "knox"))
    for d in (bootdex, serverdex, outfw, outsvc, outknox):
        os.makedirs(d, exist_ok=True)
    _javac(stubs, boot, [f for grp in ("framework", "knoxsdk") for f in _find(os.path.join(REPO, "java", grp), ".java")])
    _javac(stubs + ":" + boot, server, _find(os.path.join(REPO, "java", "services"), ".java"))
    together(lambda: d8(tools, core, [stubs], boot, bootdex), lambda: d8(tools, core, [stubs, boot], server, serverdex))
    together(lambda: dex(toolc, tools, ["edit", rules, "framework.jar", fw, outfw]),
             lambda: dex(toolc, tools, ["edit", rules, "services.jar", svc, outsvc]),
             lambda: dex(toolc, tools, ["edit", rules, "knoxsdk.jar", knox, outknox]))
    onboot = [outfw, outknox, fw, knox, os.path.join(core, "core-oj.jar"), os.path.join(core, "core-libart.jar")]
    dex(toolc, tools, ["check", bootdex, "--", *onboot])
    dex(toolc, tools, ["check", serverdex, "--", outsvc, svc, bootdex, *onboot])
    print("== hooks OK ->", o)


def build_page(toolc, tools, core, originals, out):
    print("== page: framework stubs -> javac (hand stubs + page) -> D8 -> check")
    fw = os.path.join(originals, ORIG_NAMES["framework"])
    sec = os.path.join(originals, ORIG_NAMES["secsettings"])
    net = os.path.join(core, "framework-connectivity.jar")
    rules = os.path.join(REPO, "page-rules.txt")
    o = os.path.join(out, "page")
    os.makedirs(o, exist_ok=True)
    fwstubs = os.path.join(o, "fwstubs.jar")
    dex(toolc, tools, ["stubs", fwstubs, rules, fw, net])
    srcs = _find(os.path.join(REPO, "stubs"), ".java") + _find(os.path.join(REPO, "java", "settings"), ".java")
    classes = os.path.join(o, "classes")
    _javac(fwstubs, classes, srcs)
    pagedex = os.path.join(o, "dex")
    os.makedirs(pagedex, exist_ok=True)
    # only our page classes go into the dex, never the compile-only stubs
    d8(tools, core, [fwstubs], os.path.join(classes, "com", "deathui", "afterlife", "settings"), pagedex)
    coj = os.path.join(core, "core-oj.jar")
    cla = os.path.join(core, "core-libart.jar")
    dex(toolc, tools, ["check", pagedex, "--", sec, fw, net, coj, cla])
    print("== page OK ->", o)
    return classes, pagedex, fwstubs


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
    dex(toolc, tools, ["check", appdex, "--", outsec, sec, fw, coj, cla, pagedex])
    print("== apphooks OK ->", o)


def build_sound(toolc, tools, core, originals, out, fwstubs):
    """The hook inside the app for separate app sound. It only reads a property, so the framework is all it needs."""
    print("== sound: javac -> D8 -> edit MultiSoundSetting -> check")
    fw = os.path.join(originals, ORIG_NAMES["framework"])
    app = os.path.join(originals, ORIG_NAMES["multisound"])
    o = os.path.join(out, "sound")
    classes, sounddex, edited = (os.path.join(o, d) for d in ("classes", "dex", "app"))
    for d in (sounddex, edited):
        os.makedirs(d, exist_ok=True)
    _javac(fwstubs, classes, _find(os.path.join(REPO, "java", "multisound"), ".java"))
    together(lambda: d8(tools, core, [fwstubs], classes, sounddex),
             lambda: dex(toolc, tools, ["edit", os.path.join(REPO, "apphooks.txt"), "MultiSoundSetting.apk", app, edited]))
    dex(toolc, tools, ["check", sounddex, "--", edited, app, fw, os.path.join(core, "core-oj.jar"), os.path.join(core, "core-libart.jar")])
    print("== sound OK ->", o)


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
    """Produce the five final files from the frozen originals and the dexes build produced.

    Each keeps the names of its edited dexes. framework.jar gains the dex with its own hooks and those of
    knoxsdk.jar, services.jar the dex with its own (build_hooks says why). SecSettings.apk gains
    the page dex, the app-hook dex and the pictures and the sound of assets/, MultiSoundSetting.apk
    gains the dex of its own hook. The certificates of the two apps must read back unchanged.
    """
    sys.path.insert(0, REPO)  # -I/-P keeps the script dir off sys.path, so add it for apk
    import apk  # noqa: E402
    os.makedirs(asmdir, exist_ok=True)
    H, P, A, M = (os.path.join(out, d) for d in ("hooks", "page", "apphooks", "sound"))
    rd = lambda p: open(p, "rb").read()  # noqa: E731
    edited = lambda d: {os.path.basename(p): rd(p)  # noqa: E731
                        for p in sorted(glob.glob(os.path.join(d, "classes*.dex")))}
    names = lambda p: zipfile.ZipFile(p).namelist()  # noqa: E731

    # key, output name, dir of edited dexes, extra dexes to append, is_apk
    jobs = [
        ("framework", "framework.jar", os.path.join(H, "fw"), [os.path.join(H, "dex-boot", "classes.dex")], False),
        ("services", "services.jar", os.path.join(H, "svc"), [os.path.join(H, "dex-server", "classes.dex")], False),
        ("knoxsdk", "knoxsdk.jar", os.path.join(H, "knox"), [], False),
        ("secsettings", "SecSettings.apk", os.path.join(A, "sec"),
         [os.path.join(P, "dex", "classes.dex"), os.path.join(A, "dex", "classes.dex")], True),
        ("multisound", "MultiSoundSetting.apk", os.path.join(M, "app"), [os.path.join(M, "dex", "classes.dex")], True),
    ]
    folder = os.path.join(REPO, "assets")
    assets = {"secsettings": [("assets/afterlife/" + n, rd(os.path.join(folder, n))) for n in sorted(os.listdir(folder))]}
    added = {}
    for key, outname, editdir, extra, is_apk in jobs:
        src, dst = os.path.join(originals, ORIG_NAMES[key]), os.path.join(asmdir, outname)
        replace, add = _merge_plan(names(src), edited(editdir), [rd(p) for p in extra])
        add += assets.get(key, [])
        apk.repack(src, dst, replace=replace, add=add, is_apk=is_apk)
        added[outname] = sorted([n for n, _ in add], key=lambda n: _slot_num(n) or 0)

    def cert(path):
        d = rd(path)
        found = apk.find_sig_block(d, apk.find_eocd(d)[3])
        return hashlib.sha256(apk.signer_certificate(d[found[0]:found[1]])).hexdigest() if found else None
    for key, outname in [(j[0], j[1]) for j in jobs if j[4]]:
        before, after = cert(os.path.join(originals, ORIG_NAMES[key])), cert(os.path.join(asmdir, outname))
        if before is None or before != after:
            raise ValueError(f"{outname} certificate changed: {before} -> {after}")
    print(f"== assemble OK -> {asmdir}; added per file {added}; certificates of the apps unchanged")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--originals", required=True)
    ap.add_argument("--tools", required=True)
    ap.add_argument("--core", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--hooks", action="store_true")
    ap.add_argument("--page", action="store_true")
    ap.add_argument("--assemble", metavar="DIR", help="assemble the five final files from --out into DIR")
    a = ap.parse_args()
    both = not (a.hooks or a.page or a.assemble)
    os.makedirs(a.out, exist_ok=True)
    if a.hooks or a.page or both:
        toolc = compile_tool(a.tools, a.out)
    if a.hooks or both:
        build_hooks(toolc, a.tools, a.core, a.originals, a.out)
    if a.page or both:
        page_classes, pagedex, fwstubs = build_page(toolc, a.tools, a.core, a.originals, a.out)
        together(lambda: build_apphooks(toolc, a.tools, a.core, a.originals, a.out, page_classes, pagedex),
                 lambda: build_sound(toolc, a.tools, a.core, a.originals, a.out, fwstubs))
    if a.assemble:
        assemble(a.originals, a.out, a.assemble)
    print("== build.py done")


if __name__ == "__main__":
    sys.exit(main())
