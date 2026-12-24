package com.phonidget;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.HapticFeedbackConstants;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONObject;

/** Who is in the voice channel, who is talking, and the latest messages. Tap to clear the messages. */
final class DiscordView extends View {
    private final Paint body = Look.text("sans-serif", Look.TEXT);
    private final Paint name = Look.text("sans-serif-medium", Look.TEXT);
    private final Paint dim = Look.text("sans-serif", Look.DIM);
    private JSONObject now; // null while the PC is away

    DiscordView(Context c) {
        super(c);
        setClickable(false);
    }

    void update(JSONObject m) {
        now = m;
        JSONArray messages = m == null ? null : m.optJSONArray("messages");
        setClickable(messages != null && messages.length() > 0);
        setContentDescription("Discord. " + (isClickable() ? messages.length() + " messages. Tap to clear" : "No new messages"));
        invalidate();
    }

    @Override
    public boolean performClick() {
        performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
        return super.performClick();
    }

    @Override
    protected void onDraw(Canvas c) {
        if (now == null) return;
        float u = getHeight() / 34f, right = getWidth() - 5 * u, y = 6 * u;
        for (Paint p : new Paint[]{body, name, dim}) p.setTextSize(4.4f * u);

        JSONArray messages = now.optJSONArray("messages"), people = now.optJSONArray("people");
        int count = messages == null ? 0 : messages.length();
        String channel = now.isNull("channel") ? "" : now.optString("channel");
        float headingEnd = right;
        if (count > 0) {
            dim.setTextAlign(Paint.Align.RIGHT);
            c.drawText("Clear", right, y, dim);
            dim.setTextAlign(Paint.Align.LEFT);
            headingEnd -= dim.measureText("Clear") + 3 * u;
        }
        c.drawText(Look.fit(channel.isEmpty() ? "Discord" : "Discord · " + channel, dim, headingEnd), 0, y, dim);

        String state = now.optString("state"), problem = "";
        if (state.equals("setup")) problem = "Run setup-discord on the PC";
        else if (state.equals("closed")) problem = "Not running on the PC";
        else if (state.equals("error")) problem = "Can't connect. Run setup-discord again";
        if (!problem.isEmpty()) {
            c.drawText(Look.fit(problem, body, right), 0, y + 7.6f * u, body);
            return;
        }

        int rows = 3;
        if (!channel.isEmpty()) {
            y += 7.6f * u;
            rows--;
            drawPeople(c, people, y, right, u);
        }
        if (count == 0 && channel.isEmpty()) c.drawText("No new messages", 0, y + 7.6f * u, body);
        for (int i = 0; i < Math.min(rows, count); i++) {
            JSONObject m = messages.optJSONObject(i);
            if (m == null) continue;
            y += 7.6f * u;
            String from = Look.fit(m.optString("from"), name, right * 0.4f);
            c.drawText(from, 0, y, name);
            float at = name.measureText(from) + 2 * u;
            c.drawText(Look.fit(m.optString("text"), dim, right - at), at, y, dim);
        }
    }

    /** One line of names. People who are talking come first, so they are never cut off. */
    private void drawPeople(Canvas c, JSONArray people, float y, float right, float u) {
        if (people == null) return;
        float x = 0;
        int shown = 0;
        for (int pass = 0; pass < 2; pass++) {
            for (int i = 0; i < people.length(); i++) {
                JSONObject p = people.optJSONObject(i);
                if (p == null || p.optBoolean("talking") != (pass == 0)) continue;
                int left = people.length() - shown;
                float room = right - x - (left > 1 ? 7 * u : 0); // keep space for "+3"
                if (room < 9 * u) {
                    c.drawText("+" + left, x, y, dim);
                    return;
                }
                String who = Look.fit(p.optString("name"), name, Math.min(room, right * 0.45f));
                name.setColor(pass == 0 ? Look.LIVE : p.optBoolean("muted") ? Look.DIM : Look.TEXT);
                c.drawText(who, x, y, name);
                x += name.measureText(who) + 3 * u;
                name.setColor(Look.TEXT);
                shown++;
            }
        }
    }
}
