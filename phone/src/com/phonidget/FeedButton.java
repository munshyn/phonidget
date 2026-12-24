package com.phonidget;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.HapticFeedbackConstants;
import android.view.View;

/** Turns the phone's microphone or camera on and off, and shows what it is really doing. */
final class FeedButton extends View {
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint title = Look.text("sans-serif-medium", Look.TEXT);
    private final Paint note = Look.text("sans-serif", Look.DIM);
    private final StreamService.Feed feed;
    private String problem = "";

    FeedButton(Context c, StreamService.Feed feed) {
        super(c);
        this.feed = feed;
        setClickable(true);
        feed.listener = this::refresh;
        refresh();
    }

    void setProblem(String text) {
        problem = text;
        refresh();
    }

    private void refresh() {
        setContentDescription(feed.title + ". " + status());
        invalidate();
    }

    private String status() {
        switch (feed.state) {
            case ON: return "On. Tap to turn off";
            case WAITING: return "Waiting for the PC";
            case REFUSED: return feed.reason;
            case FAILED: return "Another app is using it";
            default: return problem.isEmpty() ? "Off. Tap to turn on" : problem;
        }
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
        float u = getHeight() / 20f, w = getWidth(), left = 5 * u;
        boolean on = feed.state == StreamService.State.ON;
        boolean sound = feed == MicService.FEED;
        // Green means others can hear or see you, as on the mute button.
        fill.setColor(on ? Look.LIVE : Look.TEXT);
        fill.setAlpha(isPressed() ? 80 : on ? 42 : 20);
        c.drawRoundRect(0, 0, w, 20 * u, 5 * u, 5 * u, fill);

        float shift = on && sound ? 0 : 1.6f * u; // centred when there is no level bar
        title.setTextSize(5.2f * u);
        c.drawText(feed.title, left, 7.4f * u + shift, title);
        note.setTextSize(4 * u);
        c.drawText(Look.fit(status(), note, w - 2 * left), left, 13 * u + shift, note);
        if (!on || !sound) return;

        // -60 dB to 0 dB across the bar
        float loud = (float) Math.max(0, Math.min(1, 1 + Math.log10(Math.max(1e-4, feed.level)) / 3));
        float top = 15.8f * u, bottom = 16.6f * u, r = 0.4f * u;
        fill.setColor(Look.LINE);
        c.drawRoundRect(left, top, w - left, bottom, r, r, fill);
        fill.setColor(Look.LIVE);
        if (loud > 0) c.drawRoundRect(left, top, left + (w - 2 * left) * loud, bottom, r, r, fill);
        if (isShown()) postInvalidateDelayed(80);
    }
}
