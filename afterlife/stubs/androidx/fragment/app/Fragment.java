package androidx.fragment.app;
import android.content.Context;
import android.os.Bundle;
import android.view.View;
public class Fragment {
    public Context getContext() { return null; }
    public final Context requireContext() { return null; }
    public final FragmentActivity requireActivity() { return null; }
    public final Bundle getArguments() { return null; }
    public void onViewCreated(View v, Bundle b) {}
    public void onResume() {}
    public void onPause() {}
}
