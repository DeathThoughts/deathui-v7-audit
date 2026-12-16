"""Compile the production Java helpers against small synchronous Android test doubles."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
ANDROID = {
    'graphics.Rect': 'public class Rect {}',
    'graphics.Canvas': '''public class Canvas {
        public float sx,sy;
        public void scale(float x,float y){ sx=x;sy=y; }
    }''',
    'graphics.Picture': '''public class Picture {
        public int w,h;
        public Canvas beginRecording(int x,int y){ w=x;h=y;return new Canvas(); }
    }''',
    'animation.AnimatorListenerAdapter': '''public class AnimatorListenerAdapter {
        public void onAnimationEnd(Animator a){}
        public void onAnimationCancel(Animator a){}
    }''',
    'animation.Animator': '''public class Animator {
        public AnimatorListenerAdapter listener;
        public void addListener(AnimatorListenerAdapter x){listener=x;}
        public void removeListener(AnimatorListenerAdapter x){if (listener==x) listener=null;}
    }''',
    'view.ViewParent': 'public interface ViewParent {}',
    'view.View': '''public class View {
        public interface OnAttachStateChangeListener {
            void onViewAttachedToWindow(View view);
            void onViewDetachedFromWindow(View view);
        }
        public OnAttachStateChangeListener listener;
        public void addOnAttachStateChangeListener(OnAttachStateChangeListener x){listener=x;}
        public void removeOnAttachStateChangeListener(OnAttachStateChangeListener x){if(listener==x)listener=null;}
        public boolean visible=true;
        public float scale=1,alpha=0,translation=1;
        public ViewParent parent;
        public float getScaleX(){return scale;}
        public float getScaleY(){return scale;}
        public ViewParent getParent(){return parent;}
        public void setAlpha(float x){alpha=x;}
        public void setTranslationX(float x){translation=x;}
        public boolean getGlobalVisibleRect(android.graphics.Rect r){return visible;}
    }''',
    'view.ViewGroup': '''public class ViewGroup extends View implements ViewParent {
        public java.util.ArrayList<View> children=new java.util.ArrayList<>();
        public boolean clip;
        public void setClipChildren(boolean x){clip=x;}
        public void add(View v){children.add(v);v.parent=this;}
        public void removeView(View v){children.remove(v);v.parent=null;}
        public int getChildCount(){return children.size();}
        public View getChildAt(int i){return children.get(i);}
    }''',
    'view.ViewGroupOverlay': '''public class ViewGroupOverlay {
        public boolean fail;
        public int removed;
        public void remove(View v){if (fail) throw new IllegalStateException();++removed;}
    }''',
    'widget.ImageView': '''public class ImageView extends android.view.View {
        public Object drawable = new Object();
        public void setImageDrawable(Object d){drawable=d;}
    }''',
    'os.SystemClock': '''public class SystemClock {
        public static long time=5000;
        public static long uptimeMillis(){return time;}
    }''',
    'os.Looper': 'public class Looper { public static Looper getMainLooper(){return new Looper();} }',
    'os.Handler': '''public class Handler {
        public static java.util.Map<Runnable,Long> pending=new java.util.LinkedHashMap<>();
        public Handler(Looper l){}
        public boolean post(Runnable r){return postDelayed(r,0);}
        public boolean postDelayed(Runnable r,long t){
            if(pending.put(r,SystemClock.time+t)!=null)throw new AssertionError("duplicate callback");
            return true;
        }
        public void removeCallbacks(Runnable r){pending.remove(r);}
        public static void advance(long ms){
            SystemClock.time+=ms;
            for(Runnable r: new java.util.ArrayList<Runnable>(pending.keySet())){
                if(pending.containsKey(r)&&pending.get(r)<=SystemClock.time){pending.remove(r);r.run();}
            }
        }
    }''',
}

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    out = tmp / 'classes'
    out.mkdir()
    for name, body in ANDROID.items():
        namespace, simple = name.split('.')
        (tmp / (simple + '.java')).write_text(f'package android.{namespace};\n{body}\n')
    src = [*tmp.glob('*.java'), *(ROOT / 'src').glob('*.java'), *(ROOT / 'tests').glob('*.java'),
           ROOT / 'stubs/RT.java', ROOT / 'stubs/CenterStage$Fly2.java']
    subprocess.run(['java', '-jar', sys.argv[1], '-proc:none', '-source', '1.8', '-target', '1.8',
                    '-d', out, *src], check=True)
    for main in ('com.glass.ios26tilt.TestRecents', 'dev.codex.oneuiliveblur.TestPolicy'):
        subprocess.run(['java', '-ea', '-Xmx48m', '-cp', out, main], check=True)
