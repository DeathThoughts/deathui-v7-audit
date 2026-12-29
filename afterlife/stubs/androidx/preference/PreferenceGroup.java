package androidx.preference;
import android.content.Context;
public class PreferenceGroup extends Preference {
    public PreferenceGroup(Context c) { super(c); }
    public boolean addPreference(Preference p) { return true; }
}
