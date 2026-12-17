"""Exercise the compiled production dispatcher and rendering glue with JVM doubles."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
XP = 'de.robv.android.xposed'
LG = 'dev.codex.oneuiliveblur'
GC = 'dev.codex.glasscenter'
stubs = {
    'android.os.Looper': '''public class Looper {
        static final Looper main = new Looper();
        public static Looper getMainLooper() {return main;}
        public static Looper myLooper() {return main;}
    }''',
    'android.os.Handler': '''public class Handler {
        static java.util.LinkedHashSet<Runnable> pending = new java.util.LinkedHashSet<>();
        public Handler(Looper l) {}
        public boolean post(Runnable r){pending.add(r);return true;}
        public void removeCallbacks(Runnable r){pending.remove(r);}
        public boolean postDelayed(Runnable r, long d){return post(r);}
        public static void flush(){
            Runnable[] items=pending.toArray(new Runnable[0]);pending.clear();
            for(Runnable r:items)r.run();
        }
    }''',
    'android.net.Uri':'public class Uri {}',
    'android.database.ContentObserver':'''public class ContentObserver {
        public ContentObserver(android.os.Handler h){}
        public void onChange(boolean self){}
    }''',
    'android.content.ContentResolver':'''public class ContentResolver {
        public android.database.ContentObserver reader;
        public void registerContentObserver(android.net.Uri uri,boolean descendants,
                        android.database.ContentObserver cb){reader=cb;}
    }''',
    'android.content.Context':'''public class Context {
        public static final String SENSOR_SERVICE="sensor";
        public android.hardware.SensorManager sensors=new android.hardware.SensorManager();
        public Object getSystemService(String s){return sensors;}
    }''',
    'android.hardware.SensorManager':'''public class SensorManager {
        public static final int SENSOR_DELAY_UI=2;
        public int registered;
        public Sensor getDefaultSensor(int n){return new Sensor();}
        public boolean registerListener(SensorEventListener l,Sensor s,int rate){registered++;return true;}
        public void unregisterListener(SensorEventListener l){registered--;}
    }''',
    'android.hardware.Sensor':'public class Sensor {public static final int TYPE_GRAVITY=9;}',
    'android.hardware.SensorEventListener':'public interface SensorEventListener {}',
    'android.util.Log':'public class Log {public static int w(String a,String b,Throwable t){return 0;}}',
    'android.view.View':'''public class View {
        public interface OnAttachStateChangeListener{
            void onViewAttachedToWindow(View v);
            void onViewDetachedFromWindow(View v);
        }
        public static final int VISIBLE=0;
        public OnAttachStateChangeListener listener;
        public boolean shown=true;
        public long time=400;
        public View root=this;
        public View getRootView(){return root;}
        public long getDrawingTime(){return time;}
        public boolean isShown(){return shown;}
        public int getWindowVisibility(){return 0;}
        public int getWidth(){return 100;}
        public int getHeight(){return 40;}
        public float getAlpha(){return 1;}
        public android.content.Context getContext(){return null;}
        public void addOnAttachStateChangeListener(OnAttachStateChangeListener l){assert listener==null;listener=l;}
        public void removeOnAttachStateChangeListener(OnAttachStateChangeListener l){assert listener==l; listener=null;}
    }''',
    'android.graphics.RectF':'public class RectF {public void set(float a,float b,float c,float d){}}',
    'android.graphics.Canvas':'''public class Canvas {
        public boolean hardware=true; public int depth;
        public boolean isHardwareAccelerated(){return hardware;}
        public int save(){return ++depth;}
        public boolean clipRect(int l,int t,int r,int b){return t<b;}
        public void restoreToCount(int d){assert d==depth;depth--;}
    }''',
    XP+'.XC_MethodHook':'''public class XC_MethodHook {
        public static class MethodHookParam {
            public Object thisObject, marker;
            public Object[] args;
            public boolean suppressed;
            public void setObjectExtra(String k,Object v){marker=v;}
            public Object getObjectExtra(String k){return marker;}
            public void setResult(Object result){suppressed=true;}
        }
    }''',
    XP+'.XposedBridge':'''public class XposedBridge {
        public static void log(String ignored){}
        public static void log(Throwable t){throw new AssertionError(t);}
    }''',
    XP+'.XSharedPreferences':'''public class XSharedPreferences {
        public XSharedPreferences(String pkg,String file){assert pkg.equals("dev.codex.glasscenter");}
        public boolean getBoolean(String key,boolean def){return !System.getProperty("off","").equals(key);}
    }''',
    XP+'.callbacks.XC_InitPackageResources':'''public class XC_InitPackageResources {
        public static class InitPackageResourcesParam {public String packageName;}
    }''',
    XP+'.callbacks.XC_LoadPackage':'''public class XC_LoadPackage {
        public static class LoadPackageParam {public String packageName,processName;}
    }''',
    XP+'.IXposedHookInitPackageResources':'''public interface IXposedHookInitPackageResources {
        void handleInitPackageResources(callbacks.XC_InitPackageResources.InitPackageResourcesParam p);
    }'''.replace('callbacks.',XP+'.callbacks.'),
    XP+'.IXposedHookLoadPackage':'''public interface IXposedHookLoadPackage {
        void handleLoadPackage(callbacks.XC_LoadPackage.LoadPackageParam p);
    }'''.replace('callbacks.',XP+'.callbacks.'),
    XP+'.IXposedHookZygoteInit':'''public interface IXposedHookZygoteInit {
        public class StartupParam {}
        void initZygote(StartupParam p);
    }''',
    'com.monotonnoe.oneglass.engine.LockNotifications':'''public class LockNotifications {
        public static boolean active;
        public static boolean locked(android.content.Context c){return active;}
    }''',
    'dev.codex.iosnotifications.IosCards':'''public class IosCards{
        public static boolean isCardBackground(android.view.View v){return true;}
    }''',
    'dev.codex.iosnotifications.Module':'''public class Module {
        public static int alpha=255;
        public static int integer(Object v,String k){return k.equals("mDrawableAlpha")?alpha:0;}
        public static Object field(Object v,String k){return new float[8];}
    }''',
    LG+'.Fakes':'''import android.view.View;
        class GlassConfig {static boolean cards(){return true;}}
        class BackdropCapture {
            static int calls;
            static class Snapshot {}
            static Snapshot requestRaw(View v){calls++;return new Snapshot();}
        }
        class GlassEngine {
            static int tracked; static boolean open;
            static boolean isShadeVisible(){return open;}
            static void ensure(android.content.Context c){}
            static void track(View v){tracked++;}
            static void untrack(View v){tracked--;}
            static int headsUpDim(){return 15;}
            static int backdropDim(){return 10;}
        }
        class SystemUiLiquidGlass {
            static boolean collapsed;
            static View nearestNotificationRow(View v){return v;}
            static boolean isPrimaryNotificationBackground(View row,View v){return true;}
            static boolean isExpandedGroupSummary(View v){return false;}
            static boolean isChildOfCollapsedNotificationGroup(View v){return collapsed;}
            static boolean readBoolean(Object v,String key){return false;}
            static boolean isPressed(View v){return false;}
        }
        class LiquidGlassRenderer {
            static int draws, drops, mode;
            static void drop(View v){drops++;}
            static boolean draw(View v,android.graphics.Canvas c,android.graphics.RectF b,float[] r,boolean p,int tint){
                draws++;
                if(mode==2)throw new RuntimeException("test GPU error");
                return mode==1;
            }
        }'''
}
for name, tag in [('com.glass.ios26tilt.Gate','L'),('dev.flexy.fluidmotion.Entry','F'),
                  ('com.monotonnoe.oneglass.engine.Entry','O'),('dev.codex.iosnotifications.Module','N'),
                  ('dev.codex.oneuiliveblur.LiquidGlassModule','G'),('dev.codex.blurspring.BlurSpring','B')]:
    cls=name.rsplit('.',1)[1]
    s=stubs.get(name,'public class '+cls+' {}')
    before=s[:s.index('{')]+ ' implements '+XP+'.IXposedHookLoadPackage'
    if tag=='L':
        before+=', '+XP+'.IXposedHookZygoteInit, '+XP+'.IXposedHookInitPackageResources'
        s=s[:-1]+''' public void initZygote(StartupParam p){Trace.log+="Z";}
             public void handleInitPackageResources(de.robv.android.xposed.callbacks.XC_InitPackageResources.InitPackageResourcesParam p){Trace.log+="R";} }'''
    stubs[name]='import dev.codex.glasscenter.Trace; '+before+s[s.index('{'):-1]+'''
        public void handleLoadPackage(de.robv.android.xposed.callbacks.XC_LoadPackage.LoadPackageParam p){
            Trace.log+="'''+tag+'''";
        }
    }'''

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    out = tmp / 'classes'
    out.mkdir()
    for name, source in stubs.items():
        pkg, simple = name.rsplit('.',1)
        path=tmp/(name.replace('.','/')+'.java')
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(f'package {pkg};\n{source}\n')
    compiled = ['FrameCache','CardGlass','ShadeSensor','Rows','Entry','Updates']
    files = [*tmp.rglob('*.java'), *(ROOT/'tests').glob('*.java'),
             *(ROOT/'src'/(n+'.java') for n in compiled)]
    subprocess.run(['java','-jar',sys.argv[1],'-proc:none','-source','1.8','-target','1.8','-d',out,*files],check=True)
    java = ['java','-ea','-Xmx48m','-cp',out]
    subprocess.run(java+[LG+'.Frames'],check=True)
    for process, flag, want in [('com.android.systemui','','ZROLFNG'),
            ('com.sec.android.app.launcher','','ZOLFN'),
            ('com.samsung.android.biometrics.app.setting','','ZO'),
            ('com.android.systemui','notifications','ZROLFGB'),
            ('com.android.systemui','glass','ZROLFN'),
            ('com.android.systemui','launcher','ZOFNG'),
            ('com.android.systemui:service','','Z'),('unexpected','','Z')]:
        subprocess.run(java+['-Doff='+flag,GC+'.Trace',process,want],check=True)
    print('PASS 8 dispatch cases including disabled features, resources, duplicate callbacks and secondary processes')
