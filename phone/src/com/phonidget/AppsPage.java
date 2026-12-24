package com.phonidget;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Every app running on the PC, like Task Manager. Tap a column to sort by it. */
final class AppsPage extends LinearLayout {
    private static final class App {
        String name, copies;
        double cpu;
        long memory;
    }

    private final float u; // 1% of the panel height, as in the other views
    private final TextView back, cpu, memory;
    private final ScrollView scroll;
    private final Rows rows;
    private final List<App> apps = new ArrayList<>();
    private boolean byMemory;

    AppsPage(Context c, int panelHeight, Runnable close) {
        super(c);
        u = panelHeight / 100f;
        setOrientation(VERTICAL);
        setBackgroundColor(0xFF000000);
        setClickable(true); // so taps do not reach the panel underneath
        setPadding(0, Math.round(5 * u), 0, 0);
        back = label("‹  Apps", Gravity.START, close);
        back.setTextSize(0, 6.2f * u);
        back.setTextColor(Look.TEXT);
        back.setPadding(Math.round(7 * u), 0, 0, 0);
        back.setContentDescription("Back");
        cpu = label("CPU", Gravity.END, () -> sort(false));
        memory = label("RAM", Gravity.END, () -> sort(true));
        memory.setPadding(0, 0, Math.round(5 * u), 0);
        LinearLayout heading = new LinearLayout(c);
        heading.addView(back, new LayoutParams(0, LayoutParams.MATCH_PARENT, 1));
        heading.addView(cpu, new LayoutParams(Math.round(24 * u), LayoutParams.MATCH_PARENT));
        heading.addView(memory, new LayoutParams(Math.round(29 * u), LayoutParams.MATCH_PARENT));
        addView(heading, new LayoutParams(LayoutParams.MATCH_PARENT, Math.round(13 * u)));
        rows = new Rows(c);
        scroll = new ScrollView(c);
        scroll.setVerticalFadingEdgeEnabled(true);
        scroll.setFadingEdgeLength(Math.round(6 * u));
        scroll.addView(rows);
        addView(scroll, new LayoutParams(LayoutParams.MATCH_PARENT, 0, 1));
        setVisibility(GONE);
    }

    private TextView label(String text, int side, Runnable tapped) {
        TextView t = new TextView(getContext());
        t.setText(text);
        t.setTextSize(0, 4.4f * u);
        t.setFontFeatureSettings("tnum");
        t.setSingleLine();
        t.setGravity(side | Gravity.CENTER_VERTICAL);
        t.setOnClickListener(v -> {
            v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
            tapped.run();
        });
        return t;
    }

    boolean isOpen() { return getVisibility() == VISIBLE; }

    void open(boolean sortByMemory) {
        setVisibility(VISIBLE);
        sort(sortByMemory);
    }

    void close() {
        setVisibility(GONE);
        apps.clear();
        rows.requestLayout();
    }

    private void sort(boolean sortByMemory) {
        byMemory = sortByMemory;
        cpu.setTextColor(byMemory ? Look.DIM : Look.TEXT);
        memory.setTextColor(byMemory ? Look.TEXT : Look.DIM);
        cpu.setContentDescription("Sort by CPU");
        memory.setContentDescription("Sort by RAM");
        scroll.scrollTo(0, 0);
        arrange();
    }

    /** Totals for the whole PC, from the regular update. */
    void totals(JSONObject stats) {
        cpu.setText("CPU " + stats.optInt("cpu") + "%");
        JSONObject m = stats.optJSONObject("mem");
        if (m != null) memory.setText("RAM " + m.optInt("pct") + "%");
    }

    void update(JSONObject message) {
        JSONArray list = message.optJSONArray("list");
        if (list == null || !isOpen()) return;
        apps.clear();
        for (int i = 0; i < list.length(); i++) {
            JSONObject o = list.optJSONObject(i);
            if (o == null) continue;
            App a = new App();
            a.name = o.optString("name");
            a.copies = o.optInt("n") > 1 ? "(" + o.optInt("n") + ")" : "";
            a.cpu = o.optDouble("cpu", 0);
            a.memory = o.optLong("mem");
            apps.add(a);
        }
        arrange();
    }

    private void arrange() {
        apps.sort((a, b) -> {
            int cpuOrder = Double.compare(b.cpu, a.cpu), memoryOrder = Long.compare(b.memory, a.memory);
            if (byMemory) return memoryOrder != 0 ? memoryOrder : cpuOrder;
            return cpuOrder != 0 ? cpuOrder : memoryOrder;
        });
        rows.requestLayout();
        rows.invalidate();
    }

    private final class Rows extends View {
        private final Paint body = Look.text("sans-serif", Look.TEXT), dim = Look.text("sans-serif", Look.DIM);
        private final float tall = 7.6f * u;

        Rows(Context c) {
            super(c);
            body.setTextSize(4.4f * u);
            dim.setTextSize(4.4f * u);
        }

        @Override
        protected void onMeasure(int width, int height) {
            setMeasuredDimension(MeasureSpec.getSize(width), Math.round(Math.max(1, apps.size()) * tall + 6 * u));
        }

        @Override
        protected void onDraw(Canvas c) {
            float left = 7 * u, memoryAt = getWidth() - 5 * u, cpuAt = getWidth() - 29 * u, room = cpuAt - 16 * u - left;
            if (apps.isEmpty()) {
                c.drawText("Loading…", left, 5 * u, dim);
                return;
            }
            for (int i = 0; i < apps.size(); i++) {
                App a = apps.get(i);
                float y = i * tall + 5 * u, extra = a.copies.isEmpty() ? 0 : dim.measureText(a.copies) + 1.5f * u;
                String name = Look.fit(a.name, body, room - extra);
                c.drawText(name, left, y, body);
                c.drawText(a.copies, left + body.measureText(name) + 1.5f * u, y, dim);
                right(c, a.cpu < 0.05 ? "0%" : String.format(Locale.US, "%.1f%%", a.cpu), cpuAt, y, a.cpu < 0.05 ? dim : body);
                right(c, StatsView.size(a.memory), memoryAt, y, body);
            }
        }

        private void right(Canvas c, String s, float x, float y, Paint p) { c.drawText(s, x - p.measureText(s), y, p); }
    }
}
