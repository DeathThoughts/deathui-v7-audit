package dev.codex.oneuiliveblur;
import android.view.View;
import android.content.Context;
import android.graphics.Canvas;
import android.os.Handler;
import android.content.ContentResolver;
import com.monotonnoe.oneglass.engine.LockNotifications;
import dev.codex.glasscenter.Entry;
import dev.codex.glasscenter.Updates;
import de.robv.android.xposed.XC_MethodHook.MethodHookParam;

public class Frames {
    static int reads;
    static void draw(View view, Canvas canvas, boolean glass) {
        MethodHookParam p=new MethodHookParam();
        p.thisObject=view; p.args=new Object[]{canvas};
        CardGlass.before(p);
        assert glass==p.suppressed && glass==CardGlass.drawn(p);
        assert canvas.depth==0;
    }
    public static void main(String[] args) throws Exception {
        View a=new View(), b=new View(), other=new View();
        b.root=a;
        for(int i=0;i<1000;i++){
            Object first=FrameCache.request(a);
            for(int j=0;j<15;j++)assert FrameCache.request(b)==first;
            assert FrameCache.request(other)!=first;
            other.time++;
            FrameCache.request(other);
            Handler.flush();
        }
        assert BackdropCapture.calls==3000;
        FrameCache.request(other); FrameCache.clear(); FrameCache.request(other);
        assert BackdropCapture.calls==3002;
        Context context=new Context();
        ShadeSensor.bind(context,new android.hardware.SensorEventListener(){});
        assert context.sensors.registered==0;
        for(int i=0;i<1000;i++){
            ShadeSensor.visible(true);ShadeSensor.visible(true);
            assert context.sensors.registered==1;
            ShadeSensor.visible(false);ShadeSensor.visible(false);
            assert context.sensors.registered==0;
        }
        Canvas canvas=new Canvas();
        Entry.cardsReady=true;
        draw(a,canvas,false);
        GlassEngine.open=true;
        LockNotifications.active=true; draw(a,canvas,false);
        LockNotifications.active=false;
        SystemUiLiquidGlass.collapsed=true; draw(a,canvas,false);
        SystemUiLiquidGlass.collapsed=false;
        canvas.hardware=false;draw(a,canvas,false);
        canvas.hardware=true;
        dev.codex.iosnotifications.Module.alpha=0; draw(a,canvas,false);
        dev.codex.iosnotifications.Module.alpha=255;
        assert LiquidGlassRenderer.draws==0;
        draw(a,canvas,false);
        LiquidGlassRenderer.mode=2; draw(a,canvas,false);
        LiquidGlassRenderer.mode=1;
        for(int i=0;i<1000;i++){
            draw(a,canvas,true); draw(a,canvas,true);
            assert GlassEngine.tracked==1;
            a.listener.onViewDetachedFromWindow(a);
            assert GlassEngine.tracked==0 && a.listener==null;
        }
        assert LiquidGlassRenderer.drops==1000;
        ContentResolver resolver=new ContentResolver();
        Updates.watch(resolver,null,new Runnable(){public void run(){reads++;}});
        for(int n=0;n<100;n++)resolver.reader.onChange(false);
        Handler.flush();
        Updates.worker().submit(new Runnable(){public void run(){}}).get();
        Updates.worker().shutdown();
        assert reads==2;
        System.out.println("PASS 1000 frames, window switches, shader failure, stock fallback, row detach, sensor lifetime, coalesced reads");
    }
}
