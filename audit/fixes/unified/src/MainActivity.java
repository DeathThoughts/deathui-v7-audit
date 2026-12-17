package dev.codex.glasscenter;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.*;
import static android.view.ViewGroup.LayoutParams.*;

public final class MainActivity extends Activity {
    private static final int TEXT = 0xfff3f6ff, DIM = 0xffb3bfd2, SKY = 0xff8de5fa, BG = 0xff101521;
    private static final String[][] ENGINES = {
        {"launcher", "i Launcher", "Início, recentes e barra de status", "com.glass.ios26tilt.Settings"},
        {"fluid", "Fluid Motion", "Desbloqueio e entrada do painel", "dev.flexy.fluidmotion.SettingsActivity"},
        {"oneglass", "OneGlass", "Ícones, papel de parede e bloqueio", "com.monotonnoe.oneglass.engine.SettingsActivity"},
        {"notifications", "iOS Notifications", "Perfis, fontes e menus", "dev.codex.iosnotifications.MainActivity"},
        {"glass", "Liquid Glass", "Refração, desfoque e cartões", ""}
    };
    private LinearLayout page;
    private SharedPreferences flags;
    private boolean shared, editing;
    private int homeScroll;
    private ScrollView scroll;

    private int dp(int px) { return Math.round(px * getResources().getDisplayMetrics().density); }
    private GradientDrawable box(int color, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(radius));
        return shape;
    }
    private TextView text(String value, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setText(value);
        if (bold) t.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        t.setIncludeFontPadding(false);
        t.setLineSpacing(dp(2), 1);
        return t;
    }
    private void add(View v, int margin) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT);
        lp.topMargin = dp(margin);
        page.addView(v, lp);
    }
    private LinearLayout card() {
        LinearLayout group = new LinearLayout(this);
        group.setOrientation(LinearLayout.HORIZONTAL);
        group.setGravity(Gravity.CENTER_VERTICAL);
        group.setPadding(dp(16), dp(6), dp(8), dp(6));
        group.setBackground(box(0xff1d2638, 20));
        add(group, 8);
        return group;
    }
    private void labels(LinearLayout row, String title, String subtitle, View.OnClickListener open) {
        LinearLayout block = new LinearLayout(this);
        block.setOrientation(LinearLayout.VERTICAL);
        block.setPadding(0, dp(9), dp(4), dp(9));
        block.addView(text(title, 18, TEXT, true));
        TextView hint = text(subtitle, 13, DIM, false);
        hint.setPadding(0, dp(4), 0, 0);
        block.addView(hint);
        row.addView(block, new LinearLayout.LayoutParams(0, WRAP_CONTENT, 1));
        row.setOnClickListener(open);
        row.setFocusable(true);
    }
    private Switch toggle(LinearLayout row, String name, boolean enabled) {
        Switch button = new Switch(this);
        button.setContentDescription(name);
        button.setChecked(enabled);
        button.setMinHeight(dp(48));
        button.setMinWidth(dp(54));
        button.setGravity(Gravity.CENTER);
        row.addView(button, new LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT));
        return button;
    }
    private void header(String kicker, String title, String hint) {
        add(text(kicker, 12, SKY, true), 18);
        add(text(title, 34, TEXT, true), 6);
        add(text(hint, 15, DIM, false), 10);
    }

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        LinearLayout outer = new LinearLayout(this);
        outer.setFitsSystemWindows(true);
        outer.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0xff182c40, BG, 0xff0a0e16}));
        scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(20), dp(20), dp(20), dp(40));
        scroll.addView(page, new ScrollView.LayoutParams(MATCH_PARENT, WRAP_CONTENT));
        outer.addView(scroll, new LinearLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT));
        setContentView(outer);
        try {
            flags = getSharedPreferences("suite", MODE_WORLD_READABLE);
            shared = true;
        } catch (SecurityException e) {
            flags = getSharedPreferences("suite", MODE_PRIVATE);
        }
        if (saved != null && saved.getBoolean("editing")) optics();
        else home();
        if (saved != null) {
            homeScroll = saved.getInt("home");
            restore(saved.getInt("scroll"));
        }
    }
    private void restore(final int y) {
        scroll.post(new Runnable() { public void run() { scroll.scrollTo(0,y); } });
    }
    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putInt("scroll", scroll.getScrollY());
        out.putInt("home", homeScroll);
        out.putBoolean("editing", editing);
    }
    @Override public void onBackPressed() {
        if (editing) { home(); restore(homeScroll); }
        else super.onBackPressed();
    }
    private void home() {
        editing = false;
        page.removeAllViews();
        header("ONE UI     /     TESTE 01", "Glass Center",
               "Toque no nome para ajustar. Ao ligar ou desligar um módulo, reinicie os processos pelo LSPosed.");
        if (!shared) add(text("O acesso às preferências do LSPosed está indisponível. Ative o módulo e reabra o app para usar as chaves individuais.", 14, 0xffffc594, false), 16);
        add(text("MÓDULOS", 12, SKY, true), 26);
        for (final String[] item : ENGINES) {
            LinearLayout row = card();
            labels(row, item[1], item[2], new View.OnClickListener() {
                public void onClick(View v) {
                    if (item[3].isEmpty()) { homeScroll = scroll.getScrollY(); optics(); }
                    else startActivity(new Intent().setClassName(getPackageName(), item[3]));
                }
            });
            TextView next = text("›", 23, SKY, false);
            next.setPadding(dp(4),0,dp(10),0);
            row.addView(next);
            Switch button = toggle(row, item[1], flags.getBoolean(item[0], true));
            button.setEnabled(shared);
            button.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
                public void onCheckedChanged(CompoundButton b, boolean on) {
                    flags.edit().putBoolean(item[0],on).apply();
                    Toast.makeText(MainActivity.this, "Reinicie os processos para aplicar", Toast.LENGTH_SHORT).show();
                }
            });
        }
        add(text("ATIVAÇÃO", 12, SKY, true), 26);
        add(text("Desative os cinco módulos antigos. No LSPosed, selecione Interface do sistema e One UI Home. A biometria da Samsung é opcional para o ícone de digital do OneGlass.", 14, DIM, false), 8);
        add(text("O desbloqueio usa o Fluid Motion. Os controles da aba Unlock do i Launcher também precisam estar ligados quando ele estiver ativo.", 14, DIM, false), 12);
        add(text("i Launcher por Alireza  ·  OneGlass 8.93  ·  Fluid Motion\niOS Notifications 0.14  ·  Liquid Glass 2.8", 12, DIM, false), 22);
    }
    private void optics() {
        editing = true;
        page.removeAllViews();
        restore(0);
        TextView back = text("‹  Glass Center", 17, SKY, true);
        back.setMinHeight(dp(48));
        back.setGravity(Gravity.CENTER_VERTICAL);
        back.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { onBackPressed(); } });
        add(back,0);
        header("CENTRAL DE NOTIFICAÇÕES", "Liquid Glass", "O vidro dos cartões usa a mesma captura dos ajustes rápidos. Requer iOS Notifications e Liquid Glass ativos.");
        final SharedPreferences sp = Optics.prefs(this);
        LinearLayout row = card();
        final Switch cards = new Switch(this);
        labels(row, "Vidro nos cartões", "Com a tela desbloqueada", new View.OnClickListener() {
            public void onClick(View v) { cards.toggle(); }
        });
        cards.setContentDescription("Vidro nos cartões");
        cards.setChecked(sp.getBoolean("cards",true));
        cards.setMinHeight(dp(48));
        row.addView(cards);
        cards.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
            public void onCheckedChanged(CompoundButton b, boolean on) {
                sp.edit().putBoolean("cards",on).apply();
                Optics.changed(MainActivity.this);
            }
        });
        String[] titles = {"Opacidade fosca", "Raio do desfoque", "Desfoque do fundo", "Altura da refração",
            "Intensidade da refração", "Profundidade", "Saturação", "Dispersão", "Brilho das bordas",
            "Escurecimento do fundo", "Escurecimento dos alertas", "Cor dos botões ativos"};
        for (int i=0; i<titles.length; i++) {
            final int n=i;
            final String title=titles[n];
            final TextView label = text("",16,TEXT,true);
            final SeekBar seek = new SeekBar(this);
            seek.setMax(Optics.MAX[n]);
            seek.setContentDescription(title);
            seek.setMinimumHeight(dp(46));
            seek.setProgress(sp.getInt(Optics.KEYS[n],Optics.DEFAULTS[n]));
            label.setText(title+"   "+seek.getProgress());
            seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
                boolean touch;
                private void save(int value) {
                    sp.edit().putInt(Optics.KEYS[n], value).apply();
                    Optics.changed(MainActivity.this);
                }
                public void onProgressChanged(SeekBar s,int value,boolean user) {
                    label.setText(title+"   "+value);
                    if (user && !touch) save(value);
                }
                public void onStartTrackingTouch(SeekBar s) { touch=true; }
                public void onStopTrackingTouch(SeekBar s) { touch=false; save(s.getProgress()); }
            });
            add(label,16);
            add(seek,0);
        }
        Button reset = new Button(this);
        reset.setText("Restaurar ajustes do vidro");
        reset.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                sp.edit().clear().apply();
                Optics.changed(MainActivity.this);
                optics();
            }
        });
        add(reset,18);
    }
}
