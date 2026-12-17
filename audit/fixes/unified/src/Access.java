package dev.codex.glasscenter;
import android.content.ContentProvider;
import android.os.Binder;
import android.os.Process;
public final class Access {
    public static void check(ContentProvider p) {
        int uid = Binder.getCallingUid();
        if (uid == Process.myUid()) return;
        String[] names = p.getContext().getPackageManager().getPackagesForUid(uid);
        if (names != null) for (String name : names) {
            if ("com.android.systemui".equals(name) || "com.sec.android.app.launcher".equals(name)) return;
        }
        throw new SecurityException("Glass Center");
    }
    private Access() {}
}
