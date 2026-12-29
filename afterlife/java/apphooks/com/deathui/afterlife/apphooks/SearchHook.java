package com.deathui.afterlife.apphooks;

import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.os.UserHandle;
import android.provider.SearchIndexablesContract;
import com.android.settings.search.SettingsSearchIndexablesProvider;
import com.deathui.afterlife.settings.AfterlifeCategoryFragment;
import com.deathui.afterlife.settings.AfterlifeFragment;
import com.deathui.afterlife.settings.Strings;
import com.deathui.afterlife.settings.Toggles;
import com.deathui.afterlife.settings.UpdatesFragment;

/** Puts the page and each of its switches into the owner's search of Settings. A tap opens the right category. */
public final class SearchHook {
    private SearchHook() {}

    public static Cursor queryRawData(SettingsSearchIndexablesProvider self) {
        Cursor rows = self.real$queryRawData();
        if (!(rows instanceof MatrixCursor) || UserHandle.myUserId() != UserHandle.USER_SYSTEM) return rows;
        MatrixCursor table = (MatrixCursor) rows;
        Context ctx = self.getContext();
        add(table, AfterlifeFragment.KEY, AfterlifeFragment.NAME, AfterlifeFragment.subtitle(ctx), AfterlifeFragment.NAME, AfterlifeFragment.class);
        add(table, UpdatesFragment.KEY, UpdatesFragment.name(ctx), "", AfterlifeFragment.NAME, UpdatesFragment.class);
        for (Toggles.T t : Toggles.ALL) {
            if (t.missing) continue;
            add(table, t.row(), t.title(ctx), t.summary(ctx), Strings.cat(ctx, t.cat), AfterlifeCategoryFragment.class);
        }
        return table;
    }

    private static void add(MatrixCursor table, String key, String title, String summary, String screen, Class<?> page) {
        Object[] row = new Object[SearchIndexablesContract.INDEXABLES_RAW_COLUMNS.length];
        row[SearchIndexablesContract.COLUMN_INDEX_RAW_TITLE] = title;
        row[SearchIndexablesContract.COLUMN_INDEX_RAW_SUMMARY_ON] = summary;
        row[SearchIndexablesContract.COLUMN_INDEX_RAW_KEYWORDS] = "Afterlife, DeathUI";
        row[SearchIndexablesContract.COLUMN_INDEX_RAW_SCREEN_TITLE] = screen;
        row[SearchIndexablesContract.COLUMN_INDEX_RAW_CLASS_NAME] = page.getName();
        row[SearchIndexablesContract.COLUMN_INDEX_RAW_ICON_RESID] = 0;
        row[SearchIndexablesContract.COLUMN_INDEX_RAW_KEY] = key;
        row[SearchIndexablesContract.COLUMN_INDEX_RAW_USER_ID] = -1;
        table.addRow(row);
    }
}
