package com.glass.ios26tilt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.graphics.Canvas;
import android.graphics.Picture;
import android.os.Handler;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewGroupOverlay;
import android.widget.ImageView;
import java.lang.ref.WeakReference;

public class TestRecents {
    private static final FolderIndex folders = new FolderIndex();

    private static void sizes() {
        ViewGroup parent = new ViewGroup();
        View card = new View();
        parent.add(card);
        Picture pic = new Picture();
        assert Recents.begin(pic, card, 1080, 2340) == null;
        RT.fOv = new ViewGroupOverlay();
        Canvas canvas = Recents.begin(pic, card, 1080, 2340);
        assert pic.w == 540 && pic.h == 1170 && canvas.sx == .5f && canvas.sy == .5f;
        parent.scale = .5f;
        card.scale = .5f;
        Recents.begin(pic, card, 1080, 2340);
        assert pic.w == 270 && pic.h == 585;
        card.scale = parent.scale = 1;
        Recents.begin(pic, card, 4680, 2160);
        assert pic.h == 540 && pic.w == 1170;
        card.visible = false;
        assert Recents.begin(pic, card, 1080, 2340) == null;
        card.visible = true;
        assert Recents.begin(pic, card, 0, 2340) == null;
        RT.fOv = null;
    }

    private static void fly(boolean cancel, boolean fail) {
        CenterStage$Fly2 f = new CenterStage$Fly2();
        f.done = !cancel;
        f.iv = new ImageView();
        f.iv2 = new ImageView();
        f.iiv = new ImageView();
        RT.fOv = f.ov = new ViewGroupOverlay();
        RT.fOv2 = f.ov2 = new ViewGroupOverlay();
        f.ov.fail = fail;
        f.card = new View();
        f.content = new View();
        RT.fObj = f;
        RT.flyOn = true;
        RT.fRv = new ViewGroup();
        RT.fClV = new View[] {RT.fRv};
        RT.fClB = new boolean[] {true};
        ViewGroup list = RT.fRv;
        View src = new View();
        list.add(src);
        ImageView copy = new ImageView();
        RT.fNb = new View[] {copy,new ImageView()};
        RT.fNo = new View[] {src};
        RT.fCp = new View[] {new ImageView(),null};
        RT.fOrig = new View[] {new View(),null};
        Animator a = new Animator();
        Recents.watch(a, f);
        AnimatorListenerAdapter listener = a.listener;
        if(cancel) listener.onAnimationCancel(a);
        listener.onAnimationEnd(a);
        assert a.listener == null && RT.fObj == null && !RT.flyOn;
        assert RT.fOv == null && RT.fOv2 == null && RT.fNb == null && RT.fNo == null;
        assert RT.fClV == null && RT.fCp == null && RT.fOrig == null && RT.fRv == null;
        assert f.done && f.card.alpha == 1f && f.content.alpha == 1f;
        assert f.iv.drawable == null && f.iv2.drawable == null && copy.drawable == null;
        assert src.alpha == 1 && src.translation == 0 && list.clip;
        assert f.ov2.removed == 2;
        if(!fail) assert f.ov.removed == 4;
    }

    private static void interrupted() {
        Animator a = new Animator();
        CenterStage$Fly2 old = new CenterStage$Fly2();
        old.card = new View();
        Recents.watch(a, old);
        a.listener.onAnimationCancel(a);
        assert old.done && old.card.alpha == 1;
        Recents.watch(a, old);
        CenterStage$Fly2 newer = new CenterStage$Fly2();
        RT.fObj = newer;
        a.listener.onAnimationEnd(a);
        assert RT.fObj == newer;
        Recents.release();
    }

    private static Object[] decorate(ViewGroup group, View icon) {
        Object[] parts = {new View(), new View(), Integer.valueOf(10), new Object()};
        folders.put(icon, parts);
        group.add((View) parts[0]);
        group.add((View) parts[1]);
        assert folders.get(icon) == parts && folders.keySet().contains(icon);
        return parts;
    }

    private static WeakReference<View> abandoned() {
        ViewGroup group = new ViewGroup();
        View icon = new View();
        group.add(icon);
        decorate(group, icon);
        return new WeakReference<>(icon);
    }

    private static void rebind() {
        ViewGroup group = new ViewGroup();
        View icon = new View();
        group.add(icon);
        Object[] first = decorate(group, icon);
        icon.listener.onViewDetachedFromWindow(icon);
        assert folders.get(icon) == null;
        Object[] fresh = decorate(group, icon);
        Handler.advance(0);
        assert group.getChildCount() == 3 && first[0] == null && first[3] == null;
        assert folders.get(icon) == fresh;
        icon.listener.onViewDetachedFromWindow(icon);
        Handler.advance(0);
        assert group.getChildCount() == 1 && folders.keySet().isEmpty();
    }

    public static void main(String[] args) throws Exception {
        sizes();
        interrupted();
        for(int i=0;i<1000;i++) {
            fly(i % 2 == 0, i % 7 == 0);
            rebind();
        }
        WeakReference<View> old = abandoned();
        for(int i=0;i<30 && old.get()!=null;i++){ System.gc(); Thread.sleep(10); }
        assert old.get() == null : "index retained icon through sibling/parent";
        System.out.println("PASS sizes, 1000 end/cancel and folder rebind cycles, stale listener, weak ownership");
    }
}
