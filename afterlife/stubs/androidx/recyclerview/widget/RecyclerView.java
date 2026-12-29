package androidx.recyclerview.widget;
import android.content.Context;
import android.graphics.Canvas;
import android.view.View;
import android.view.ViewGroup;
public class RecyclerView extends ViewGroup {
    public RecyclerView(Context c) { super(c); }
    @Override protected void onLayout(boolean changed, int l, int t, int r, int b) {}
    public final void addItemDecoration(ItemDecoration d) {}
    public static class State {}
    public abstract static class ViewHolder {
        public final View itemView;
        public ViewHolder(View v) { itemView = v; }
    }
    public abstract static class ItemDecoration {
        public void onDraw(Canvas c, RecyclerView list, State s) {}
    }
}
