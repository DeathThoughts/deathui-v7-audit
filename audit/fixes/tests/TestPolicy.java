package dev.codex.oneuiliveblur;
import android.os.Handler;

class GlassEngine {
    static boolean visible;
    static boolean isShadeVisible(){return visible;}
}
class BackdropCapture {
    static int ticks, expiries;
    static void liveTick(){++ticks;}
    static void forgetCache(){++expiries;}
}
public class TestPolicy {
    public static void main(String[] args) {
        assert BackdropPolicy.interval() == 250;
        BackdropPolicy.opening();
        assert BackdropPolicy.interval() == 50;
        Handler.advance(2000);
        assert BackdropCapture.expiries == 1;
        GlassEngine.visible = true;
        BackdropPolicy.visibility(true);
        BackdropPolicy.heightChanged(150f);
        for(int i=0;i<1000;i++) BackdropPolicy.complete();
        assert Handler.pending.size() == 1;
        Handler.advance(50);
        assert BackdropCapture.ticks == 1;
        Handler.advance(135);
        BackdropPolicy.heightChanged(150f);
        assert BackdropPolicy.interval() == 250;
        BackdropPolicy.afterTick();
        GlassEngine.visible = false;
        BackdropPolicy.visibility(false);
        Handler.advance(1999);
        assert BackdropCapture.expiries == 1;
        GlassEngine.visible = true;
        BackdropPolicy.visibility(true);
        Handler.advance(5);
        assert BackdropCapture.expiries == 1;
        GlassEngine.visible = false;
        BackdropPolicy.visibility(false);
        Handler.advance(1800);
        BackdropPolicy.complete();
        Handler.advance(201);
        assert BackdropCapture.expiries == 1;
        Handler.advance(1799);
        assert BackdropCapture.expiries == 2 && Handler.pending.isEmpty();
        System.out.println("PASS cadence, callback coalescing, aborted opening, close/reopen and late capture expiry");
    }
}
