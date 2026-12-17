package dev.codex.glasscenter;
import de.robv.android.xposed.IXposedHookZygoteInit.StartupParam;
import de.robv.android.xposed.callbacks.XC_InitPackageResources.InitPackageResourcesParam;
import de.robv.android.xposed.callbacks.XC_LoadPackage.LoadPackageParam;
public class Trace {
    public static String log="";
    public static void main(String[] args){
        Entry e=new Entry();
        e.initZygote(new StartupParam());
        InitPackageResourcesParam r=new InitPackageResourcesParam();
        r.packageName=args[0];
        e.handleInitPackageResources(r);
        LoadPackageParam p=new LoadPackageParam();
        p.packageName=args[0].split(":")[0];
        p.processName=args[0];
        e.handleLoadPackage(p);
        e.handleLoadPackage(p);
        assert log.equals(args[1]) : log;
        assert Entry.cardsReady==log.contains("NG");
    }
}
