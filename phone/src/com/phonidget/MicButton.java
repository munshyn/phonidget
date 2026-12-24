package com.phonidget;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.HapticFeedbackConstants;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONObject;

/** One button for every microphone on the PC. It shows what Windows reports, never a guess. */
final class MicButton extends View {
    enum State {OFFLINE, NO_MIC, LIVE, MUTED}

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint icon = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint title = Look.text("sans-serif-medium", Look.TEXT);
    private final Paint note = Look.text("sans-serif", Look.DIM);
    private State state = State.OFFLINE;
    private String mics = "";

    MicButton(Context c) {
        super(c);
        icon.setStyle(Paint.Style.STROKE);
        icon.setStrokeCap(Paint.Cap.ROUND);
        title.setTextAlign(Paint.Align.CENTER);
        note.setTextAlign(Paint.Align.CENTER);
        setClickable(true);
        show(State.OFFLINE, "");
    }

    State state() { return state; }

    void update(JSONObject m) {
        JSONArray names = m.optJSONArray("names");
        int count = names == null ? 0 : names.length();
        String s = m.optString("state");
        show(s.equals("live") ? State.LIVE : s.equals("muted") ? State.MUTED : State.NO_MIC,
                count == 1 ? names.optString(0).replaceAll("(\\s+Microphone)?\\s*\\(.*", "") : count > 1 ? "All " + count + " mics" : "");
    }

    void disconnected() { show(State.OFFLINE, ""); }

    private void show(State s, String names) {
        state = s;
        mics = names;
        setEnabled(s == State.LIVE || s == State.MUTED);
        setContentDescription(label() + ". " + hint());
        invalidate();
    }

    private String label() {
        switch (state) {
            case LIVE: return "Mic on";
            case MUTED: return "Mic muted";
            case NO_MIC: return "No microphone";
            default: return "Not connected";
        }
    }

    private String hint() {
        return state == State.LIVE ? "Tap to mute" : state == State.MUTED ? "Tap to unmute" : "";
    }

    @Override
    public boolean performClick() {
        performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
        return super.performClick();
    }

    @Override
    protected void drawableStateChanged() {
        super.drawableStateChanged();
        invalidate(); // pressed look
    }

    @Override
    protected void onDraw(Canvas c) {
        float u = getHeight() / 44f, right = getWidth(), x = right / 2, y = 15 * u;
        int color = state == State.LIVE ? Look.LIVE : state == State.MUTED ? Look.MUTED : Look.DIM;

        // A dark tint rather than a bright block: easier on the eyes and on an OLED screen.
        fill.setColor(color);
        fill.setAlpha(isPressed() ? 90 : isEnabled() ? 42 : 18);
        c.drawRoundRect(0, 0, right, 44 * u, 5 * u, 5 * u, fill);

        icon.setColor(color);
        icon.setStrokeWidth(1.5f * u);
        c.drawRoundRect(x - 3.5f * u, y - 10 * u, x + 3.5f * u, y + 3.5f * u, 3.5f * u, 3.5f * u, icon);
        c.drawArc(x - 7 * u, y - 7 * u, x + 7 * u, y + 7 * u, 0, 180, false, icon);
        c.drawLine(x, y + 7 * u, x, y + 10.5f * u, icon);
        if (state == State.MUTED) c.drawLine(x - 9 * u, y - 10 * u, x + 9 * u, y + 9 * u, icon);

        title.setTextSize(7.5f * u);
        title.setColor(isEnabled() ? Look.TEXT : Look.DIM);
        c.drawText(label(), x, 33.5f * u, title);
        note.setTextSize(3.8f * u);
        c.drawText(Look.fit(mics.isEmpty() ? hint() : hint() + " · " + mics, note, right - 6 * u), x, 39.8f * u, note);
    }
}
