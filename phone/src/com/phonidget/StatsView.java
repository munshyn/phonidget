package com.phonidget;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.os.SystemClock;
import android.text.format.DateFormat;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.SimpleTimeZone;
import java.util.TimeZone;

/** Clock, date, PC load and the busiest apps. */
final class StatsView extends View {
    private static final int HISTORY = 60; // seconds shown in each graph

    private static final class Meter {
        final String name;
        final float[] history = new float[HISTORY];
        int count;
        int value = -1;
        String detail = "";

        Meter(String name) { this.name = name; }

        void add(int v, String d) {
            value = v;
            detail = d;
            System.arraycopy(history, 1, history, 0, HISTORY - 1);
            history[HISTORY - 1] = v;
            count = Math.min(HISTORY, count + 1);
        }

        void clear() {
            value = -1;
            count = 0;
            detail = "";
        }
    }

    private final Meter cpu = new Meter("CPU"), gpu = new Meter("GPU"), memory = new Meter("RAM");
    private final Meter[] meters = {cpu, gpu, memory};
    private final Paint clock = Look.text("sans-serif-light", Look.TEXT);
    private final Paint big = Look.text("sans-serif", Look.TEXT);
    private final Paint body = Look.text("sans-serif", Look.TEXT);
    private final Paint dim = Look.text("sans-serif", Look.DIM);
    private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private JSONArray apps;
    private String network = "";
    private boolean connected;

    // This phone is offline and its own clock drifts, so follow the PC's time and count on from it.
    private long pcTime, pcTimeAt;
    private TimeZone zone = TimeZone.getDefault();
    private final Runnable tick = this::tick;

    StatsView(Context c) {
        super(c);
        line.setStyle(Paint.Style.STROKE);
        line.setStrokeCap(Paint.Cap.ROUND);
        line.setStrokeJoin(Paint.Join.ROUND);
    }

    void update(JSONObject m) {
        connected = true;
        pcTime = m.optLong("time");
        pcTimeAt = SystemClock.elapsedRealtime();
        zone = new SimpleTimeZone(m.optInt("zone"), "PC");
        cpu.add(m.optInt("cpu"), "");
        JSONObject g = m.optJSONObject("gpu");
        if (g == null) gpu.clear();
        else gpu.add(g.optInt("pct"), g.optInt("temp") + "°C");
        JSONObject r = m.optJSONObject("mem");
        if (r != null) memory.add(r.optInt("pct"), Math.round(r.optLong("used") / 1073741824.0) + " of " + size(r.optLong("total")));
        JSONObject n = m.optJSONObject("net");
        if (n != null) network = "↓ " + size(n.optLong("down")) + "/s  ↑ " + size(n.optLong("up")) + "/s";
        apps = m.optJSONArray("apps");
        invalidate();
    }

    void disconnected() {
        connected = false;
        for (Meter m : meters) m.clear();
        apps = null;
        network = "";
        invalidate();
    }

    private Date now() {
        return new Date(pcTime == 0 ? System.currentTimeMillis() : pcTime + SystemClock.elapsedRealtime() - pcTimeAt);
    }

    private void tick() {
        invalidate();
        postDelayed(tick, 1000 - now().getTime() % 1000);
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        tick();
    }

    @Override
    protected void onDetachedFromWindow() {
        removeCallbacks(tick);
        super.onDetachedFromWindow();
    }

    static String size(long bytes) {
        if (bytes >= 10L << 30) return Math.round(bytes / 1073741824.0) + " GB";
        if (bytes >= 1L << 30) return String.format(Locale.US, "%.1f GB", bytes / 1073741824.0);
        if (bytes >= 10L << 20) return Math.round(bytes / 1048576.0) + " MB";
        if (bytes >= 1L << 20) return String.format(Locale.US, "%.1f MB", bytes / 1048576.0);
        return Math.round(bytes / 1024.0) + " KB";
    }

    private String format(String pattern, Date when) {
        SimpleDateFormat f = new SimpleDateFormat(pattern, Locale.getDefault());
        f.setTimeZone(zone);
        return f.format(when);
    }

    @Override
    protected void onDraw(Canvas c) {
        float u = getHeight() / 100f, left = 7 * u, right = getWidth() - 5 * u, width = right - left;
        Date now = now();

        boolean day24 = DateFormat.is24HourFormat(getContext());
        String time = format(day24 ? "HH:mm" : "h:mm", now);
        clock.setTextSize(30 * u);
        c.drawText(time, left - 1.5f * u, 28 * u, clock);
        float after = left + clock.measureText(time) + 4 * u;
        body.setTextSize(6.2f * u);
        dim.setTextSize(6.2f * u);
        if (!day24) c.drawText(format("a", now), after, 12.5f * u, dim);
        c.drawText(format("EEEE", now), after, 20 * u, body);
        c.drawText(format("d MMMM", now), after, 28 * u, dim);

        float gap = 5 * u, cell = (width - 2 * gap) / 3;
        dim.setTextSize(4.4f * u);
        dim.setTextAlign(Paint.Align.RIGHT);
        c.drawText(network, right, 12.5f * u, dim);
        dim.setTextAlign(Paint.Align.LEFT);
        for (int i = 0; i < meters.length; i++) drawMeter(c, meters[i], left + i * (cell + gap), cell, u);

        dim.setTextSize(4.4f * u);
        body.setTextSize(4.4f * u);
        if (!connected) {
            c.drawText("Waiting for the PC", left, 73 * u, body);
            c.drawText("Check the cable, and start Phonidget on the PC.", left, 80 * u, dim);
            return;
        }
        float cpuAt = left + cell, y = 72 * u; // the Discord box takes the rest
        c.drawText("Busiest apps", left, y, dim);
        for (int i = 0; apps != null && i < Math.min(3, apps.length()); i++) {
            JSONObject a = apps.optJSONObject(i);
            if (a == null) continue;
            y += 7.6f * u;
            c.drawText(Look.fit(a.optString("name"), body, cell - 11 * u), left, y, body);
            body.setTextAlign(Paint.Align.RIGHT);
            c.drawText(Math.round(a.optDouble("cpu")) + "%", cpuAt, y, body);
            body.setTextAlign(Paint.Align.LEFT);
        }
    }

    private void drawMeter(Canvas c, Meter m, float x, float w, float u) {
        boolean busy = m.value >= 90;
        dim.setTextSize(4.4f * u);
        c.drawText(m.name, x, 41 * u, dim);
        dim.setTextAlign(Paint.Align.RIGHT);
        c.drawText(m.detail, x + w, 41 * u, dim);
        dim.setTextAlign(Paint.Align.LEFT);
        big.setTextSize(11 * u);
        big.setColor(m.value < 0 ? Look.DIM : busy ? Look.BUSY : Look.TEXT);
        c.drawText(m.value < 0 ? "–" : m.value + "%", x, 52 * u, big);

        float bottom = 63 * u, tall = 8 * u;
        line.setStrokeWidth(0.25f * u);
        line.setColor(Look.LINE);
        c.drawLine(x, bottom, x + w, bottom, line);
        if (m.count < 2) return;
        path.rewind();
        for (int i = HISTORY - m.count; i < HISTORY; i++) {
            float px = x + w * i / (HISTORY - 1), py = bottom - tall * m.history[i] / 100;
            if (i == HISTORY - m.count) path.moveTo(px, py);
            else path.lineTo(px, py);
        }
        line.setStrokeWidth(0.5f * u);
        line.setColor(busy ? Look.BUSY : Look.GRAPH);
        c.drawPath(path, line);
    }
}
