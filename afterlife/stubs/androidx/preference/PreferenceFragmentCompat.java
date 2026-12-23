package androidx.preference;
import android.os.Bundle;
import androidx.fragment.app.Fragment;
public abstract class PreferenceFragmentCompat extends Fragment {
    public PreferenceManager getPreferenceManager() { return null; }
    public void setPreferenceScreen(PreferenceScreen s) {}
    public abstract void onCreatePreferences(Bundle b, String rootKey);
}
