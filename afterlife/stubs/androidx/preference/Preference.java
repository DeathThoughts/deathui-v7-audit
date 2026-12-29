package androidx.preference;
import android.content.Context;
import android.os.Bundle;
public class Preference {
    public Preference(Context c) {}
    public void setTitle(CharSequence t) {}
    public void setSummary(CharSequence s) {}
    public void setKey(String k) {}
    public void setFragment(String f) {}
    public Bundle getExtras() { return null; }
    public final void setSelectable(boolean b) {}
    public final void setVisible(boolean b) {}
    public final void setDotVisibility(boolean b) {}
    public final void setLayoutResource(int layout) {}
    public void setEnabled(boolean b) {}
    public final void seslSetRoundedBg(int corners) {}
    public void onBindViewHolder(PreferenceViewHolder h) {}
    public final void setPersistent(boolean b) {}
    public void setOnPreferenceClickListener(OnPreferenceClickListener l) {}
    public void setOnPreferenceChangeListener(OnPreferenceChangeListener l) {}
    public interface OnPreferenceClickListener { boolean onPreferenceClick(Preference p); }
    public interface OnPreferenceChangeListener { boolean onPreferenceChange(Preference p, Object v); }
}
