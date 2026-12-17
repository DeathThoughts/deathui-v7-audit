#!/usr/bin/env python3
"""Merge only the five exact audited APKs. Keep imported binaries outside the source tree."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

HERE = Path(__file__).resolve().parent
FIX = HERE.parent
sys.path.insert(0, str(FIX))
import build as base
import patches
from build import run, digest, check, dex_name, dex_classes
from patches import method, body, cut, edit, replace

HOME = 'com.glass.ios27tilt'
LOCK = 'com.monotonnoe.oneglass'
LIQ = 'dev.codex.oneuiliquidglass'
NOTIFY = 'dev.codex.iosnotifications'
FLUID = 'dev.flexy.fluidmotion'
PACKAGE = 'dev.codex.glasscenter'
LG = 'Ldev/codex/oneuiliveblur/'
NT = 'Ldev/codex/iosnotifications/'
FM = 'Ldev/flexy/fluidmotion/'
CENTER = 'Ldev/codex/glasscenter/'
PARAM = 'Lde/robv/android/xposed/XC_MethodHook$MethodHookParam;'
VM = ['java', '-Xmx1800m']


def versions(src, tools):
    hashes = {Path(path).parent.name: sha for sha, path in
              (line.split() for line in (FIX.parent/'apk_sha256.txt').read_text().splitlines())}
    inputs = {pkg: src / pkg / 'base.apk' for pkg in (HOME, LOCK, LIQ, NOTIFY, FLUID)}
    for pkg, apk in inputs.items():
        check(digest(apk) == hashes[pkg], 'Different input APK ' + pkg)
        run(*signer(tools), 'verify', apk)
    return inputs


def signer(tools):
    return ['java', '-cp', tools/'signer.jar', 'com.android.apksigner.ApkSignerTool']


def disassemble(tools, path, out):
    run(*VM, '-cp', tools/'apktool.jar', 'com.android.tools.smali.baksmali.Main',
        'd', '-l', '-o', out, path)


def prepare(tools, inputs, unpack):
    unpack.mkdir()
    for pkg, apk in inputs.items():
        print('Reading', pkg, flush=True)
        source = unpack / pkg
        if pkg in (HOME, LOCK):
            run(*VM, '-jar', tools/'apktool.jar', 'd', '-s', '-p', unpack/'framework',
                '-o', source, apk)
        else:
            source.mkdir()
        with zipfile.ZipFile(apk) as z:
            for asset in z.namelist():
                if asset.startswith('assets/fonts/') or asset == 'assets/liquid_glass_notice.txt':
                    z.extract(asset, source)
            for n in range(1,14):
                name = dex_name(n)
                if name not in z.namelist():
                    break
                if pkg == HOME and n in (2, 13):
                    # Keep the exact Kotlin runtime, discard the older embedded motion engine.
                    continue
                data = z.read(name)
                dex_classes(data)
                path = source/name
                path.write_bytes(data)
                tree = source/('code'+str(n))
                disassemble(tools, path, tree)
                if pkg == LIQ and n == 1:
                    # No AndroidX, material settings activity, unused JNI bridge or bundled Kotlin.
                    feature = tree/'dev/codex/oneuiliveblur'
                    feature.rename(source/'feature')
                    shutil.rmtree(tree)
                    feature.parent.mkdir(parents=True)
                    (source/'feature').rename(feature)
                    for f in feature.glob('*.smali'):
                        if f.stem.split('$')[0] in ('R','GlassSettingsActivity','NativeGlassBridge'):
                            f.unlink()
                if pkg == FLUID and n == 2:
                    # The same two switches in the launcher control the sole Fluid Motion installer.
                    patches.fluid(tree, True)
                elif n in patches.MODULES[pkg]:
                    patches.MODULES[pkg][n](tree)
    (unpack/'ready').write_text('ok')


def resources(unpack, app):
    lock = unpack/LOCK
    home = unpack/HOME
    app.mkdir()
    shutil.copytree(lock/'res', app/'res')
    shutil.copytree(home/'res/drawable', app/'res/drawable')
    shutil.copytree(home/'res/mipmap', app/'res/mipmap')
    for pkg in (HOME, NOTIFY, LIQ):
        shutil.copytree(unpack/pkg/'assets', app/'assets', dirs_exist_ok=True)
    (app/'assets/xposed_init').write_text(PACKAGE+'.Entry\n')
    (app/'assets/credits.txt').write_text(
        'Glass Center for private testing\ni Launcher 1.0 by Alireza\nOneGlass 8.93\n'
        'Fluid Motion 0.1.0\niOS Notifications 0.14-header2\nLiquid Glass 2.8.0\n'
        'See liquid_glass_notice.txt for the original license.\n')
    shutil.copy2(HERE/'ic_center.xml', app/'res/drawable/ic_center.xml')
    shutil.copy2(HERE/'AndroidManifest.xml', app/'AndroidManifest.xml')
    yml = (lock/'apktool.yml').read_text()
    yml = replace(yml, 'minSdkVersion: 31', 'minSdkVersion: 35')
    yml = replace(yml, 'versionCode: 330', 'versionCode: 1')
    yml = replace(yml, 'versionName: 8.93', 'versionName: 1.0-test1')
    (app/'apktool.yml').write_text(yml)
    # Preserve OneGlass resources (including translations) and rebase launcher icons.
    public = app/'res/values/public.xml'
    full = ET.parse(public)
    moved = {}
    for item in ET.parse(home/'res/values/public.xml').getroot():
        kind = item.attrib['type']
        old = item.attrib['id']
        if kind == 'drawable':
            new = '0x%08x' % (int(old,16) + 2)
        elif kind == 'mipmap':
            new = '0x7f050000'
        elif kind == 'array':
            continue
        elif kind == 'string':
            # These R fields are metadata only. Resolve against the existing named strings.
            new = next(e.attrib['id'] for e in full.getroot()
                       if e.attrib['type'] == kind and e.attrib['name'] == item.attrib['name'])
            moved[old] = new
            continue
        else:
            raise ValueError(kind)
        moved[old] = new
        item.set('id', new)
        full.getroot().append(item)
    full.write(public, encoding='utf-8', xml_declaration=True)
    shutil.copyfile(home/'classes2.dex', app/'classes2.dex')
    return moved


def icons(s, moved):
    def change(m):
        old = m.group(0)
        return moved.get(old, old)
    s = re.sub(r'\b0x7f0[1-4][0-9a-f]{4}\b', change, s)
    return re.sub(r'const/high16 ([vp][0-9]+, 0x7f0[1-5][0-9a-f]{4})',r'const \1',s)


def import_classes(unpack, tree, moved):
    tree.mkdir()
    repeats = []
    for pkg in (HOME, LOCK, LIQ, NOTIFY, FLUID):
        src = unpack / pkg
        for folder in sorted(src.glob('code*'),key=lambda p:int(p.name[4:])):
            for f in folder.rglob('*.smali'):
                rel = f.relative_to(folder)
                if (str(rel).startswith('io/orvex/oneui/settings/') and
                        f.stem.split('$')[0] not in ('ModulePrefs','SettingsProvider')):
                    # Unregistered legacy screens refer to an absent AppCompat app and its R class.
                    continue
                dst = tree/rel
                if dst.exists():
                    check(pkg == HOME and folder.name == 'code4' and
                          str(rel).startswith('dev/flexy/pixelstatusicons/'), str(rel))
                    # The original class loader resolves the first definition.
                    repeats.append(f.stem)
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                s = f.read_text()
                if pkg == HOME:
                    if str(rel).startswith('dev/flexy/pixelstatusicons/'):
                        s = icons(s, moved)
                    s = s.replace('"com.glass.ios27tilt"', '"'+PACKAGE+'"')
                    s = s.replace('"dev.flexy.pixelstatusicons"', '"'+PACKAGE+'"')
                    s = s.replace('dev.flexy.pixelstatusicons.settings', PACKAGE+'.icons')
                    if str(rel).startswith('io/orvex/oneui/settings/'):
                        s = s.replace('content://io.orvex.oneui.settings','content://'+PACKAGE+'.genie')
                        s = s.replace('"io.orvex.oneui"', '"'+PACKAGE+'"').replace('"settings"', '"genie_settings"')
                    s = s.replace('The animation values are fixed to your tuning.',
                                  'Adjust timing and easing in Glass Center / Fluid Motion.')
                if pkg == NOTIFY:
                    s = s.replace('dev.codex.iosnotifications.config', PACKAGE+'.config')
                    s = s.replace('"dev.codex.iosnotifications"', '"'+PACKAGE+'"')
                if pkg == LOCK:
                    s = s.replace('com.monotonnoe.oneglass.engine.settings', PACKAGE+'.lock')
                    s = s.replace('"com.monotonnoe.oneglass.engine.', '"'+PACKAGE+'.events.')
                if pkg == FLUID:
                    s = s.replace('dev.flexy.fluidmotion.settings', PACKAGE+'.motion')
                    s = s.replace('"settings"', '"fluid_settings"')
                    if f.name == 'R$drawable.smali':
                        s = icons(s, moved)
                    if f.name == 'R$string.smali':
                        s = icons(s, moved)
                dst.write_text(s)
    check(len(repeats)==6, 'Unexpected status icon classes')
    print('Kept first definition of', ', '.join(sorted(repeats)), flush=True)


def integrate(tree):
    # No second unlock installer or fixed Bundle. Respect the original unlock switches.
    def gate(s):
        s = replace(s, '    invoke-static {p1}, Lcom/glass/ios26tilt/Gate;->u1('
                       'Lde/robv/android/xposed/callbacks/XC_LoadPackage$LoadPackageParam;)V', '')
        return method(s,'u1',body('.locals 0\n    return-void'))
    edit(tree, 'Lcom/glass/ios26tilt/Gate', gate)
    edit(tree, FM+'Entry', lambda s: replace(s, 'const-string v2, "launcher"',
                                            'const-string v2, "glasscenter"', 2))
    def watch(s):
        # Keep the original currentApplication() lookup and serialized registration.
        # Remove obsolete debug scopes with the instructions that used their registers.
        s = re.sub(r'(?m)^    \.(?:(?:end |restart )?local) [^\n]*\n','',s)
        return cut(s,'    new-instance v2, Landroid/os/HandlerThread;', '    :try_end_54', f'''    invoke-virtual {{v1}}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;
    move-result-object v4
    new-instance v5, {FM}RemoteSettings$$ExternalSyntheticLambda0;
    invoke-direct {{v5, v4}}, {FM}RemoteSettings$$ExternalSyntheticLambda0;-><init>(Landroid/content/ContentResolver;)V
    sget-object v6, {FM}Settings;->URI:Landroid/net/Uri;
    invoke-static {{v4, v6, v5}}, {CENTER}Updates;->watch(Landroid/content/ContentResolver;Landroid/net/Uri;Ljava/lang/Runnable;)V
    new-instance v4, Landroid/os/Handler;
    invoke-static {{}}, Landroid/os/Looper;->getMainLooper()Landroid/os/Looper;
    move-result-object v5
    invoke-direct {{v4, v5}}, Landroid/os/Handler;-><init>(Landroid/os/Looper;)V
    sput-object v4, {FM}RemoteSettings;->handler:Landroid/os/Handler;
''')
    edit(tree, FM+'RemoteSettings', lambda s: method(s,'watch',watch))
    edit(tree, NT+'Appearance',lambda s: replace(s,
         'Ljava/util/concurrent/Executors;->newSingleThreadExecutor()',
         CENTER+'Updates;->worker()'))

    def config(s):
        return s + f'''
.method public call(Ljava/lang/String;Ljava/lang/String;Landroid/os/Bundle;)Landroid/os/Bundle;
    .locals 1
    invoke-direct {{p0}}, {NT}ConfigProvider;->check()V
    const-string v0, "glass"
    invoke-virtual {{v0, p1}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :unknown
    invoke-virtual {{p0}}, {NT}ConfigProvider;->getContext()Landroid/content/Context;
    move-result-object v0
    invoke-static {{v0}}, {CENTER}Optics;->snapshot(Landroid/content/Context;)Landroid/os/Bundle;
    move-result-object v0
    return-object v0
    :unknown
    const/4 v0, 0x0
    return-object v0
.end method
'''
    edit(tree, NT+'ConfigProvider', config)

    def guard(s):
        return method(s, 'call', lambda b: re.sub(r'(    \.locals \d+\n)',r'\1' +
            '    invoke-static {p0}, '+CENTER+'Access;->check(Landroid/content/ContentProvider;)V\n',b,count=1))
    for delegate in ['Lio/orvex/oneui/settings/SettingsProvider', FM+'SettingsProvider', 'Ldev/flexy/pixelstatusicons/SettingsProvider']:
        edit(tree, delegate, guard)

    def engine(s):
        s = replace(s, '.method private static reloadSettings(', '.method static reloadSettings(')
        s = method(s, 'read', body(f'''.locals 0
    invoke-static {{p1, p2, p3, p4}}, {LG}GlassConfig;->read(Ljava/lang/String;III)I
    move-result p0
    return p0'''))
        s = method(s, 'ensure', lambda b: cut(b, '    :goto_51', '    :cond_b5',
            f'    :goto_51\n    invoke-static {{v1}}, {LG}GlassConfig;->attach(Landroid/content/Context;)V\n'))
        # Track notification invalidation without the register() prefetch.
        start = s.index('.method public static register(')
        end = s.index('.end method', start) + len('.end method')
        track = s[start:end].replace('static register(', 'static track(')
        track = replace(track, f'invoke-static {{p0}}, {LG}BackdropCapture;->request(Landroid/view/View;){LG}BackdropCapture$Snapshot;', '')
        return s + '\n' + track + '\n'
    edit(tree, LG+'GlassEngine', engine)
    def capture(s):
        s = replace(s, '.method static request(', '.method static requestRaw(')
        s = method(s, 'forgetCache', lambda b: replace(b, '    .locals 4',
            '    .locals 4\n    invoke-static {}, '+LG+'FrameCache;->clear()V'))
        return s + f'''
.method static request(Landroid/view/View;){LG}BackdropCapture$Snapshot;
    .locals 1
    invoke-static {{p0}}, {LG}FrameCache;->request(Landroid/view/View;){LG}BackdropCapture$Snapshot;
    move-result-object v0
    return-object v0
.end method
'''
    edit(tree, LG+'BackdropCapture', capture)
    def expose(s):
        for n in ('isChildOfCollapsedNotificationGroup','isExpandedGroupSummary',
                  'isPrimaryNotificationBackground','isPressed','nearestNotificationRow','readBoolean'):
            s = replace(s, '.method private static '+n+'(', '.method static '+n+'(')
        return s
    edit(tree, LG+'SystemUiLiquidGlass', expose)
    edit(tree, NT+'Module',lambda s: replace(s, '.method static field(','.method public static field('))
    edit(tree, NT+'IosCards',lambda s: replace(s, '.method static isCardBackground(',
                                               '.method public static isCardBackground('))
    edit(tree, 'Lcom/monotonnoe/oneglass/engine/LockNotifications',lambda s:
         replace(replace(s, '.class final ', '.class public final '),
                 '.method static locked(','.method public static locked('))
    def draw(s):
        s = replace(s, '.method protected beforeHookedMethod(', '.method private prepareRadius(')
        s = method(s, 'afterHookedMethod', lambda b: replace(b, '    .locals 7',f'''    .locals 7
    invoke-static {{p1}}, {LG}CardGlass;->drawn({PARAM})Z
    move-result v0
    if-eqz v0, :original_edge
    return-void
    :original_edge'''))
        return s + f'''
.method protected beforeHookedMethod({PARAM})V
    .locals 0
    invoke-direct {{p0, p1}}, {NT}Module$5;->prepareRadius({PARAM})V
    invoke-static {{p1}}, {LG}CardGlass;->before({PARAM})V
    return-void
.end method
'''
    edit(tree, NT+'Module$5', draw)


def compile_helpers(tools, work, tree):
    android, xp = tools/'android.jar', tools/'xposed-api-82.jar'
    classes, dex = work/'classes', work/'helpers'
    classes.mkdir()
    dex.mkdir()
    stubs = list((HERE/'stubs').glob('*.java')) + [FIX/'stubs/RT.java', FIX/'stubs/CenterStage$Fly2.java']
    with zipfile.ZipFile(android) as jar:
        if 'android/view/ViewGroupOverlay.class' not in jar.namelist():
            stubs.append(FIX/'stubs/ViewGroupOverlay.java')
    sources = sorted((FIX/'src').glob('*.java')) + sorted((HERE/'src').glob('*.java'))
    run('java','-jar',tools/'ecj.jar','-proc:none','-source','1.8','-target','1.8',
        '-cp',os.pathsep.join(map(str,[android,xp])),'-d',classes,*stubs,*sources)
    names = {f.stem for f in sources}
    files = sorted(f for f in classes.rglob('*.class') if f.stem.split('$')[0] in names)
    check(names == {f.stem.split('$')[0] for f in files}, 'Missing compiled Java')
    run(*VM,'-cp',tools/'r8.jar','com.android.tools.r8.D8','--min-api','29','--no-desugaring',
        '--lib',android,'--classpath',xp,'--classpath',classes,'--output',dex,*files)
    generated = dex_classes((dex/'classes.dex').read_bytes())
    check(len(generated)==len(files),'Helper inventory')
    for name in generated:
        check(not (tree/(name[1:-1].decode()+'.smali')).exists(), 'Duplicate '+str(name))
    disassemble(tools,dex/'classes.dex',tree)


def lifecycle(tree):
    def remove(cls, name, field, interface, operation):
        opcode = 'invoke-interface' if interface else 'invoke-virtual'
        return f'''
.method static {name}(Landroid/view/View;)V
    .locals 1
    sget-object v0, {LG}{cls};->{field}
    monitor-enter v0
    :begin
    {opcode} {{v0, p0}}, {field.split(':')[1]}->remove(Ljava/lang/Object;){operation}
    monitor-exit v0
    :end
    .catchall {{:begin .. :end}} :failure
    return-void
    :failure
    move-exception p0
    monitor-exit v0
    throw p0
.end method
'''
    def engine(s):
        s = method(s, 'registerGravitySensor', body(f'''.locals 1
    new-instance v0, {LG}GlassEngine$2;
    invoke-direct {{v0}}, {LG}GlassEngine$2;-><init>()V
    invoke-static {{p0, v0}}, {LG}ShadeSensor;->bind(Landroid/content/Context;Landroid/hardware/SensorEventListener;)V
    return-void'''))
        visible = '    sput-boolean p0, '+LG+'GlassEngine;->shadeVisible:Z'
        s = method(s, 'setShadeVisible', lambda b: replace(b,visible,visible+
            '\n    invoke-static {p0}, '+LG+'ShadeSensor;->visible(Z)V'))
        s = method(s,'invalidateAll',lambda b: replace(b,
            '    invoke-virtual {v2}, Landroid/view/View;->postInvalidateOnAnimation()V',
            '''    invoke-virtual {v2}, Landroid/view/View;->isShown()Z
    move-result v3
    if-eqz v3, :cond_7
    invoke-virtual {v2}, Landroid/view/View;->postInvalidateOnAnimation()V'''))
        return s + remove('GlassEngine','untrack','VIEWS:Ljava/util/Set;',True,'Z')
    edit(tree,LG+'GlassEngine',engine)
    edit(tree,LG+'LiquidGlassRenderer',lambda s: s+remove('LiquidGlassRenderer','drop',
             'STATES:Ljava/util/WeakHashMap;',False,'Ljava/lang/Object;'))

    def recents(s):
        rv = 'Landroidx/recyclerview/widget/RecyclerView;'
        s = s.replace('instance-of v2, v1, '+rv,
                      'invoke-static {v1}, '+CENTER+'RecentsType;->supportsSuppression(Ljava/lang/Object;)Z\n    move-result v2')
        return s.replace(rv, 'Landroid/view/ViewGroup;')
    for tail in ('CaL','CaU','CaStA','CaStB'):
        edit(tree,'Lcom/glass/ios26tilt/RT$'+tail,recents)


def validate_links(tree, apk, tools, work, unpack, app):
    raw = work/'unpacked'
    run(*VM, '-jar', tools/'apktool.jar','d','-s','-p',unpack/'framework','-o',raw,apk)
    with zipfile.ZipFile(apk) as z:
        check(z.read('assets/xposed_init') == (PACKAGE+'.Entry\n').encode(),'entry')
        check(not any(n.startswith('lib/') for n in z.namelist()), 'Unexpected JNI payload')
        for file in (app/'assets').rglob('*'):
            if file.is_file():
                check(z.read(str(file.relative_to(app))) == file.read_bytes(), 'Missing asset '+str(file))
        dex = [n for n in z.namelist() if re.fullmatch(r'classes\d*\.dex',n)]
        check(set(dex)=={'classes.dex','classes2.dex'},'Bad dex list')
        all_classes=set()
        for name in dex:
            out = work/('check_'+name)
            disassemble(tools,raw/name,out)
            subset = dex_classes(z.read(name))
            check(not subset & all_classes and len(list(out.rglob('*.smali')))==len(subset),'Class conflict')
            all_classes.update(subset)
            if name=='classes.dex':
                check({('L'+str(f.relative_to(tree))[:-6]+';').encode() for f in tree.rglob('*.smali')}==subset,
                      'Compiled helper/source mismatch')
    check(not any(c.startswith((b'Lde/robv/', b'Landroidx/')) for c in all_classes), 'Bundled host implementation')
    a='{http://schemas.android.com/apk/res/android}'
    manifest=ET.parse(raw/'AndroidManifest.xml').getroot()
    check(manifest.attrib['package']==PACKAGE,'Package')
    check([e.get(a+'name') for e in manifest.findall('uses-permission')]==['android.permission.SET_WALLPAPER'],
          'Unexpected permissions')
    activities=manifest.findall('application/activity')
    providers=manifest.findall('application/provider')
    check(len(activities)==5 and sum(e.get(a+'exported')=='true' for e in activities)==1,'Settings')
    check(len({e.get(a+'authorities') for e in providers})==len(providers)==5,'Authorities')
    for tag in [*activities,*providers]:
        check(('L'+tag.get(a+'name').replace('.','/')+';').encode() in all_classes, 'Component')
    def ids(p):
        return {(e.get('type'),e.get('name')):e.get('id') for e in ET.parse(p/'res/values/public.xml').getroot()}
    after=ids(raw)
    for key,value in ids(app).items():
        check(after.get(key)==value,'Wrong resource '+str(key))
    scope=ET.parse(raw/'res/values/arrays.xml').getroot().find("string-array[@name='xposed_scope']")
    check({e.text for e in scope}=={'com.android.systemui','com.sec.android.app.launcher',
                                   'com.samsung.android.biometrics.app.setting'}, 'LSPosed scope')
    # Verify class references and declared method/field links in the rebuilt DEX.
    files={'L'+str(f.relative_to(tree))[:-6]+';':f.read_text() for f in tree.rglob('*.smali')}
    members={}
    parents={}
    for cls,s in files.items():
        members[cls]=set(re.findall(r'^\.method .*?([^ \n]+\(\S*)$',s,re.M))
        members[cls].update(re.findall(r'^\.field .*?([^ \n]+:\S+)',s,re.M))
        parents[cls]=re.search(r'^\.super (\S+)',s,re.M).group(1)
    for owner,s in files.items():
        for ref in set(re.findall(r'L(?:com|io|dev|androidx|kotlin)/[\w/$-]+;',s)):
            if ref.startswith('Lcom/android/tools/r8/annotations/') or ref=='Lkotlin/collections/HashMap;':
                continue # D8 metadata and a Kotlin type alias in an annotation
            check(ref.encode() in all_classes, 'Missing '+ref+' from '+owner)
        for cls,member in re.findall(r'(L[\w/$-]+;)->(\S+)',s):
            if cls not in files: continue
            current=cls
            while current in members and member not in members[current]:
                current=parents[current]
            if current=='Ljava/lang/Object;':
                check(member.split('(')[0] in ('equals','toString','hashCode','getClass','clone'),
                      'Missing member '+cls+member)
    for cls in ('com.glass.ios26tilt.Gate','dev.flexy.fluidmotion.Entry',
                'com.monotonnoe.oneglass.engine.Entry','dev.codex.iosnotifications.Module',
                'dev.codex.oneuiliveblur.LiquidGlassModule','dev.codex.blurspring.BlurSpring'):
        methods=members['L'+cls.replace('.','/')+';']
        check('<init>()V' in methods and any(n.startswith('handleLoadPackage(') for n in methods),cls)
    check('->u1(' not in files['Lcom/glass/ios26tilt/Gate;'],'Embedded installer')
    check('->hookNotifications(' not in files[LG+'SystemUiLiquidGlass;'],'Duplicate card hook')
    check('HandlerThread;' not in files[FM+'RemoteSettings;'],'Duplicate worker')
    for p in providers:
        check(any(('content://'+p.get(a+'authorities')) in s for s in files.values()), 'Unreferenced provider')
    rebuild=work/'d8check'
    rebuild.mkdir()
    run(*VM,'-cp',tools/'r8.jar','com.android.tools.r8.D8','--min-api','34','--no-desugaring',
        '--lib',tools/'android.jar','--classpath',tools/'xposed-api-82.jar','--output',rebuild,
        raw/'classes.dex',raw/'classes2.dex')
    check(dex_classes((rebuild/'classes.dex').read_bytes())==all_classes, 'D8 roundtrip')
    print(len(all_classes),'classes,',len(after),'resource IDs, scopes, providers, DEX links and D8 OK',flush=True)


def build(args, work):
    tools=args.tools.resolve()
    inputs=versions(args.apks.resolve(),tools)
    unpack=work/'sources'
    prepare(tools,inputs,unpack)
    tree,app=work/'tree',work/'app'
    moved=resources(unpack,app)
    import_classes(unpack,tree,moved)
    integrate(tree)
    lifecycle(tree)
    compile_helpers(tools,work,tree)
    run(*VM,'-cp',tools/'apktool.jar','com.android.tools.smali.smali.Main','a','-a','29','-o',
        app/'classes.dex',tree)
    raw=work/'raw.apk'
    run(*VM, '-jar',tools/'apktool.jar','b','-p',unpack/'framework','-o',raw,app)
    aligned=work/'aligned.apk'
    base.write_apk(raw,aligned,{})
    env=dict(os.environ)
    key=args.keystore
    if key is None:
        key=work/'test.p12'
        env['STOREPASS']=secrets.token_urlsafe(32)
        run('keytool','-genkeypair','-storetype','PKCS12','-keystore',key,'-alias',args.alias,
            '-storepass:env','STOREPASS','-dname','CN=Glass Center Experimental','-validity','3650',
            '-keyalg','RSA','-keysize','3072',env=env)
    else:
        check(bool(env.get('STOREPASS')), 'Set STOREPASS for your keystore')
    apk=work/'signed.apk'
    sign=signer(tools)
    run(*sign,'sign','--ks',key,'--ks-key-alias',args.alias,'--ks-pass','env:STOREPASS',
        '--key-pass','env:STOREPASS','--v2-signing-enabled','true','--v3-signing-enabled','true',
        '--v4-signing-enabled','false','--out',apk,aligned,env=env)
    run(*sign,'verify',apk)
    report=run(*sign,'verify','--verbose','--min-sdk-version','24',apk)
    for v in ('v2','v3'):
        check(re.search(rf'Verified using {v} scheme .*: true',report),v)
    base.verify_payload(raw,apk,{})
    validate_links(tree,apk,tools,work,unpack,app)
    args.out.parent.mkdir(exist_ok=True,parents=True)
    with args.out.open('xb') as output, apk.open('rb') as signed:
        shutil.copyfileobj(signed,output)
    print('Signed v2 + v3, alignment and CRC OK')
    print('Input/apk bytes:',sum(f.stat().st_size for f in inputs.values()),apk.stat().st_size)
    print(digest(args.out),args.out)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--apks',type=Path,required=True)
    parser.add_argument('--tools',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--keystore',type=Path)
    parser.add_argument('--alias',default='glass-center')
    args=parser.parse_args()
    check(not args.out.exists(),'Choose a fresh output file')
    with tempfile.TemporaryDirectory(prefix='glass-center-') as folder:
        build(args,Path(folder))
