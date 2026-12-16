"""Version-locked, method-scoped changes for the APKs in audit/apk_sha256.txt."""
import re
from pathlib import Path

LAUNCH = 'Lcom/glass/ios26tilt/'
GENIE = 'Lio/orvex/oneui/xposed/hooks/OneUiGenieTransitionHooks'
CAPTURE = 'Ldev/codex/oneuiliveblur/BackdropCapture;'
ENGINE = 'Ldev/codex/oneuiliveblur/GlassEngine;'
FOCUS = 'Ldev/codex/iosnotifications/HomeHooks$Focus;'
VIEW = 'Landroid/view/View;'
WEAK = 'Ljava/lang/ref/WeakReference;'
OBJ = 'Ljava/lang/Object;'
BITMAP = 'Landroid/graphics/Bitmap;'


def replace(s, old, new, count=1):
    if s.count(old) != count:
        raise ValueError(f'Expected {count} x {old!r}, got {s.count(old)}')
    return s.replace(old, new)


def method(s, name, fn):
    pattern = r'(^\.method [^\n]*?\b' + re.escape(name) + r'\([^\n]*\n)(.*?)(^\.end method)'
    matches = list(re.finditer(pattern, s, re.M | re.S))
    if len(matches) != 1:
        raise ValueError(f'{len(matches)} matches for {name}')
    m = matches[0]
    return s[:m.start(2)] + fn(m[2]) + s[m.end(2):]


def cut(s, start, end, new):
    a = s.index(start)
    b = s.index(end, a + len(start))
    return s[:a] + new + s[b:]


def body(code):
    return lambda _: '    ' + code.strip() + '\n'


def edit(root, cls, fn):
    file = root / (cls[1:].rstrip(';') + '.smali')
    old = file.read_text()
    new = fn(old)
    if old == new:
        raise ValueError(f'No changes in {file}')
    file.write_text(new)


def launcher(root):
    def card(s):
        s = replace(s, 'invoke-virtual {v3, v1, v2}, Landroid/graphics/Picture;->beginRecording(II)Landroid/graphics/Canvas;',
                    f'invoke-static {{v3, p0, v1, v2}}, {LAUNCH}Recents;->begin(Landroid/graphics/Picture;{VIEW}II)Landroid/graphics/Canvas;')
        s = replace(s, 'move-result-object v4\n\n    instance-of v5, p0,',
                    'move-result-object v4\n    if-eqz v4, :cond_12c\n\n    instance-of v5, p0,')
        # Track each copy before overlay.add/layout, which can throw on detach.
        for reg in ('v6', 'p2'):
            add = s.index(f'    invoke-virtual {{v5, {reg}}}, Landroid/view/ViewGroupOverlay;->add')
            base = s.index('    sget-object v5, ' + LAUNCH + 'RT;->fNb:', add)
            last = s.index('\n', s.index(f'    aput-object {reg}, v5, v4', base))
            # Reload v5 (the overlay) after recording the reference.
            tracked = s[base:last]
            overlay = 'fOv' if reg == 'v6' else 'fOv2'
            s = (s[:add] + tracked + f'\n    sget-object v5, {LAUNCH}RT;->{overlay}:Landroid/view/ViewGroupOverlay;\n'
                 + s[add:base] + s[last:])
        return s

    def rt(s):
        def folders(b):
            b = replace(b, 'Ljava/util/WeakHashMap;', LAUNCH + 'FolderIndex;', 2)
            return replace(b, ':try_start_0\n', f''':try_start_0
    invoke-virtual {{p0}}, {VIEW}->isAttachedToWindow()Z
    move-result v0
    if-eqz v0, :cond_210
''')
        s = method(s, 'fbApply', folders)
        s = method(s, 'nbOne', card)
        s = method(s, 'flyEnd', body(f'''.locals 0
    invoke-static {{}}, {LAUNCH}Recents;->release()V
    return-void'''))
        s = method(s, 'flyFrame', lambda b: cut(b, '    :cond_28b\n', '    :try_end_2b1', '    :cond_28b\n'))
        # Live Blur marks each managed background. Preserve the separate glow.
        s = method(s, 'wgBlur', lambda b: replace(b, ':try_start_0\n', ''':try_start_0
    const-string v0, "OneUILiveBlur:view"
    invoke-static {p0, v0}, Lde/robv/android/xposed/XposedHelpers;->getAdditionalInstanceField(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;
    move-result-object v0
    sget-object v1, Ljava/lang/Boolean;->TRUE:Ljava/lang/Boolean;
    invoke-virtual {v1, v0}, Ljava/lang/Boolean;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-nez v0, :goto_43
'''))
        return s

    edit(root, LAUNCH + 'RT', rt)
    add = 'invoke-virtual {v12, v11}, Landroid/animation/ValueAnimator;->addUpdateListener(Landroid/animation/ValueAnimator$AnimatorUpdateListener;)V'
    edit(root, LAUNCH + 'CenterStage$RecentsFly', lambda s: replace(s, add, add +
         f'\n    invoke-static {{v12, v11}}, {LAUNCH}Recents;->watch(Landroid/animation/Animator;{LAUNCH}CenterStage$Fly2;)V'))
    edit(root, LAUNCH + 'CenterStage$Fly2', lambda s: method(s, 'onAnimationUpdate',
         lambda b: cut(b, '    const/4 v5, 0x1\n\n    new-instance v5, ' + LAUNCH + 'CenterStage$Restore;',
                       '    :cond_17e\n', '')))


def genie(root):
    frame = GENIE + '$Frame;'
    pose = GENIE + '$DrawPose;'
    session = GENIE + '$PlayerGenieSession;'
    # Cache weak references across frames when the object is unchanged.
    refs = [(frame, 'player', OBJ, 2), (pose, 'bgView', VIEW, 5), (pose, 'fgView', VIEW, 2)]

    def weaken(s, cls, field, typ):
        s = replace(s, f'.field {field}:{typ}', f'.field {field}:{WEAK}')
        needle = rf'iput-object (v\d+), (v\d+), {re.escape(cls)}->{field}:{typ}'
        s, n = re.subn(needle, lambda m: f'invoke-virtual {{{m[2]}, {m[1]}}}, {cls}->remember_{field}({typ})V', s)
        if n != 1:
            raise ValueError(field)
        return s + f'''
.method final read_{field}(){typ}
    .locals 1
    iget-object v0, p0, {cls}->{field}:{WEAK}
    if-eqz v0, :none
    invoke-virtual {{v0}}, {WEAK}->get(){OBJ}
    move-result-object v0
    check-cast v0, {typ}
    return-object v0
    :none
    const/4 v0, 0x0
    return-object v0
.end method

.method final remember_{field}({typ})V
    .locals 1
    invoke-virtual {{p0}}, {cls}->read_{field}(){typ}
    move-result-object v0
    if-eq v0, p1, :done
    new-instance v0, {WEAK}
    invoke-direct {{v0, p1}}, {WEAK}-><init>({OBJ})V
    iput-object v0, p0, {cls}->{field}:{WEAK}
    :done
    return-void
.end method
'''
    for cls, field, typ, _ in refs:
        edit(root, cls, lambda s: weaken(s, cls, field, typ))

    def hooks(s):
        for cls, field, typ, count in refs:
            needle = rf'iget-object (v\d+), (v\d+), {re.escape(cls)}->{field}:{typ}'
            s, n = re.subn(needle, lambda m: f'invoke-virtual {{{m[2]}}}, {cls}->read_{field}(){typ}\n    move-result-object {m[1]}', s)
            if n != count:
                raise ValueError((field, n))
        # A second weak read in render can legitimately be null.
        get_bg = f'invoke-virtual {{v2}}, {VIEW}->getBackground()Landroid/graphics/drawable/Drawable;'
        s = method(s, 'render3DContainerContents', lambda b: replace(b, get_bg + '\n\n    move-result-object v2', 'if-eqz v2, :cond_9a\n    ' + get_bg + '\n\n    move-result-object v2'))
        s = replace(s, 'CAPTURE_MAX_SHORT_SIDE_PX:F = 540.0f', 'CAPTURE_MAX_SHORT_SIDE_PX:F = 480.0f')
        s = method(s, 'computeCaptureScale', lambda b: replace(b, '0x44070000    # 540.0f', '0x43f00000    # 480.0f'))
        # Reset has already invalidated outstanding captures via captureGen.
        point = f'iput v2, v1, {session}->captureGen:I'
        return replace(s, point, point + f'\n    invoke-virtual {{v1}}, {session}->releaseImages()V')

    edit(root, GENIE, hooks)
    edit(root, GENIE + '$1', lambda s: method(s, 'afterHookedMethod', lambda b: replace(b, '.locals 2', '.locals 3')
        .replace('    if-nez v0, :cond_12', f'''    invoke-static {{}}, {GENIE};->-$$Nest$sfgetCURRENT_FRAME()Ljava/lang/ThreadLocal;
    move-result-object v1
    invoke-virtual {{v1}}, Ljava/lang/ThreadLocal;->get(){OBJ}
    move-result-object v1
    if-eqz v1, :restore_previous
    if-eq v1, v0, :restore_previous
    check-cast v1, {frame}
    const/4 v2, 0x0
    iput-object v2, v1, {frame}->primaryUpdateInfo:{OBJ}
    iput-object v2, v1, {frame}->stagedPose:{pose}
    :restore_previous
    if-nez v0, :cond_12''')))
    edit(root, session, lambda s: s + f'''
.method final releaseImages()V
    .locals 2
    const/4 v0, 0x0
    iput-object v0, p0, {session}->appBitmap:{BITMAP}
    iput-object v0, p0, {session}->shaderBoundBitmap:{BITMAP}
    iput-object v0, p0, {session}->placeholderShaderBoundBitmap:{BITMAP}
    iput-object v0, p0, {session}->bitmapShader:Landroid/graphics/BitmapShader;
    iput-object v0, p0, {session}->placeholderShader:Landroid/graphics/BitmapShader;
    iget-object v1, p0, {session}->bitmapPaint:Landroid/graphics/Paint;
    invoke-virtual {{v1, v0}}, Landroid/graphics/Paint;->setShader(Landroid/graphics/Shader;)Landroid/graphics/Shader;
    iget-object v1, p0, {session}->placeholderPaint:Landroid/graphics/Paint;
    invoke-virtual {{v1, v0}}, Landroid/graphics/Paint;->setShader(Landroid/graphics/Shader;)Landroid/graphics/Shader;
    iget-object v1, p0, {session}->reusablePose:{pose}
    iput-object v0, v1, {pose}->appBitmap:{BITMAP}
    iput-object v0, v1, {pose}->placeholderBitmap:{BITMAP}
    iget-object v1, p0, {session}->reusableFrame:{frame}
    iput-object v0, v1, {frame}->primaryUpdateInfo:{OBJ}
    iput-object v0, v1, {frame}->stagedPose:{pose}
    return-void
.end method
''')


def liquid(root):
    policy = 'Ldev/codex/oneuiliveblur/BackdropPolicy;'
    renderer = 'Ldev/codex/oneuiliveblur/LiquidGlassRenderer;'
    def capture(s):
        s = replace(s, '.field private static final REFRESH_MS:J = 0x10L', '')
        s = replace(s, '.field private static final CLEAN_REFRESH_DELAY_MS:J = 0x2bcL', '')
        s = replace(s, 'REQUESTED_SCALE:F = 1.0f', 'REQUESTED_SCALE:F = 0.375f')
        s = method(s, 'captureFrame', lambda b: replace(b, '0x3f000000    # 0.5f', '0x3ec00000    # 0.375f'))
        s = method(s, 'scheduleIfNeeded', lambda b: replace(b, 'const-wide/16 v4, 0x10',
                   f'invoke-static {{}}, {policy}->interval()J\n    move-result-wide v4'))
        s = method(s, 'captureForShadeOpening', body(f'''.locals 1
    invoke-static {{}}, {policy}->opening()V
    sget-object v0, {CAPTURE}->anchor:{WEAK}
    invoke-virtual {{v0}}, {WEAK}->get(){OBJ}
    move-result-object v0
    if-eqz v0, :done
    invoke-static {{}}, {CAPTURE}->scheduleIfNeeded()V
    :done
    return-void'''))
        s = method(s, 'finishCapture', lambda b: cut(b, '    sget-object v0, ' + CAPTURE + '->MAIN:',
                   '    return-void', f'    invoke-static {{}}, {policy}->complete()V\n'))
        s = method(s, 'onShadeVisibilityChanged', body(f'''.locals 0
    invoke-static {{p0}}, {policy}->visibility(Z)V
    return-void'''))
        # The old synthetic callback used to make a fresh capture on close.
        s = method(s, 'lambda$onShadeVisibilityChanged$3', body('.locals 0\n    return-void'))
        call = f'invoke-static {{}}, {CAPTURE}->scheduleIfNeeded()V'
        s = method(s, 'liveTick', lambda b: replace(b, call, call + f'\n    invoke-static {{}}, {policy}->afterTick()V'))
        # Preserve visible consumers outside the shade. Registrations from a
        # hidden view should not restart a capture loop after close.
        s = method(s, 'request', lambda b: replace(b, '    if-eqz p0, :cond_64', f'''    if-eqz p0, :cond_64
    invoke-virtual {{p0}}, {VIEW}->isShown()Z
    move-result v0
    if-eqz v0, :cond_64
    invoke-virtual {{p0}}, {VIEW}->getWindowVisibility()I
    move-result v0
    if-nez v0, :cond_64'''))
        return s + f'''
.method static forgetCache()V
    .locals 4
    const/4 v0, 0x0
    sput-object v0, {CAPTURE}->bitmap:{BITMAP}
    const-wide/16 v0, 0x0
    sput-wide v0, {CAPTURE}->lastCapture:J
    sget-wide v0, {CAPTURE}->generation:J
    const-wide/16 v2, 0x1
    add-long/2addr v0, v2
    sput-wide v0, {CAPTURE}->generation:J
    invoke-static {{}}, {renderer}->forgetStates()V
    return-void
.end method
'''
    edit(root, CAPTURE, capture)
    edit(root, renderer, lambda s: s + f'''
.method static forgetStates()V
    .locals 2
    sget-object v0, {renderer}->STATES:Ljava/util/WeakHashMap;
    monitor-enter v0
    :begin
    invoke-virtual {{v0}}, Ljava/util/WeakHashMap;->clear()V
    monitor-exit v0
    :end
    .catchall {{:begin .. :end}} :unlock
    return-void
    :unlock
    move-exception v1
    monitor-exit v0
    throw v1
.end method
''')
    edit(root, 'Ldev/codex/oneuiliveblur/SystemUiLiquidGlass$25', lambda s: replace(s,
         '    const/high16 p1, 0x3f000000', f'    invoke-static {{p0}}, {policy}->heightChanged(F)V\n    const/high16 p1, 0x3f000000'))


def oneglass(root):
    # Keep the existing eviction code, including shader and lens invalidation.
    edit(root, 'Lcom/monotonnoe/oneglass/engine/LiquidGlass$2', lambda s: method(s, 'removeEldestEntry',
         lambda b: replace(b, 'const/16 v0, 0xa', 'const/16 v0, 0x5')))


def notifications(root):
    effect = 'Landroid/graphics/RenderEffect;'

    def apply(b):
        # Cache only the last chain. Clear it on reset. The fade and window
        # background blur still use the original unquantized progress/radius.
        start = '    const v5, 0x3e4ccccd    # 0.2f'
        b = replace(b, start, f'''    const/high16 v5, 0x40000000
    div-float v10, v3, v5
    invoke-static {{v10}}, Ljava/lang/Math;->round(F)I
    move-result v10
    invoke-static {{v7, v10}}, Ljava/lang/Math;->max(II)I
    move-result v10
    int-to-float v10, v10
    mul-float/2addr v10, v5
    sget v11, {FOCUS}->lastRadius:F
    cmpl-float v11, v11, v10
    if-nez v11, :fresh_effect
    sget-object v11, {FOCUS}->lastEffect:{effect}
    if-eqz v11, :fresh_effect
    move-object v2, v11
    goto/16 :goto_ab
    :fresh_effect
    sput v10, {FOCUS}->lastRadius:F
{start}''')
        b = replace(b, '    invoke-static {v3, v3, v5}, ' + effect + '->createBlurEffect',
                    f'    sget v10, {FOCUS}->lastRadius:F\n    invoke-static {{v10, v10, v5}}, ' + effect + '->createBlurEffect')
        b = replace(b, '    goto :goto_ab\n', f'    sput-object v2, {FOCUS}->lastEffect:{effect}\n    goto :goto_ab\n')
        return b

    def patch(s):
        s = replace(s, '.field private static value:F', f'''.field private static lastRadius:F
.field private static lastEffect:{effect}
.field private static value:F''')
        s = method(s, 'apply', apply)
        return method(s, 'reset', lambda b: replace(b, '    sput-object v1, ' + FOCUS + '->ghost:',
                      f'    sput-object v1, {FOCUS}->lastEffect:{effect}\n    sput-object v1, ' + FOCUS + '->ghost:'))
    edit(root, FOCUS, patch)


def fluid(root, embedded):
    """Each class loader gets a different Entry. Claim just the common hooks."""
    entry = 'Ldev/flexy/fluidmotion/Entry;'
    owner = 'launcher' if embedded else 'standalone'

    def patch(s):
        for name, switch in [('AppUnlock', 'uZoom'), ('UnlockFlyIn', 'uFly')]:
            call = f'invoke-static {{v0}}, Ldev/flexy/fluidmotion/{name};->install(Ljava/lang/ClassLoader;)V'
            s = replace(s, call, f'invoke-static {{v0}}, {entry}->install{name}Once(Ljava/lang/ClassLoader;)V')
            check = ''
            if embedded:
                check = f'''const-string v0, "{switch}"
    invoke-static {{v0}}, {LAUNCH}Gate;->on(Ljava/lang/String;)Z
    move-result v0
    if-eqz v0, :done'''
            s += f'''
.method private static install{name}Once(Ljava/lang/ClassLoader;)V
    .locals 4
    {check}
    invoke-static {{}}, Ljava/lang/System;->getProperties()Ljava/util/Properties;
    move-result-object v0
    const-string v1, "dev.flexy.fluidmotion.{name}.memoryFixOwner"
    const-string v2, "{owner}"
    invoke-virtual {{v0, v1, v2}}, Ljava/util/Properties;->putIfAbsent(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v3
    if-nez v3, :done
    :start
    invoke-static {{p0}}, Ldev/flexy/fluidmotion/{name};->install(Ljava/lang/ClassLoader;)V
    :end
    .catchall {{:start .. :end}} :failed
    :done
    return-void
    :failed
    move-exception v3
    invoke-virtual {{v0, v1, v2}}, Ljava/util/Properties;->remove(Ljava/lang/Object;Ljava/lang/Object;)Z
    throw v3
.end method
'''
        return s
    edit(root, entry, patch)


MODULES = {
    'com.glass.ios27tilt': {7: launcher, 11: genie, 13: lambda path: fluid(path, True)},
    'dev.codex.oneuiliquidglass': {1: liquid},
    'dev.flexy.fluidmotion': {2: lambda path: fluid(path, False)},
    'dev.codex.iosnotifications': {1: notifications},
    'com.monotonnoe.oneglass': {1: oneglass},
}
