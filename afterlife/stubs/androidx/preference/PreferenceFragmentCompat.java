package androidx.preference;
import android.os.Bundle;
import androidx.fragment.app.Fragment;
import androidx.recyclerview.widget.RecyclerView;
public abstract class PreferenceFragmentCompat extends Fragment {
    public PreferenceManager getPreferenceManager() { return null; }
    public void setPreferenceScreen(PreferenceScreen s) {}
    public final RecyclerView getListView() { return null; }
    public abstract void onCreatePreferences(Bundle b, String rootKey);
}
