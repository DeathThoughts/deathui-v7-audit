package dev.codex.glasscenter;
import android.view.ViewGroup;

/** Test the host class hierarchy without linking the module to a second RecyclerView class loader. */
public final class RecentsType {
    public static boolean supportsSuppression(Object view) {
        if (!(view instanceof ViewGroup)) return false;
        for (Class<?> type = view.getClass(); type != null; type = type.getSuperclass())
            if ("androidx.recyclerview.widget.RecyclerView".equals(type.getName())) return true;
        return false;
    }
}
