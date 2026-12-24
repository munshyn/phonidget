package com.phonidget;

import android.graphics.Paint;
import android.graphics.Typeface;

/** Colours and text styles shared by the panel. */
final class Look {
    static final int TEXT = 0xFFEDEFEE;
    static final int DIM = 0xFF909894;
    static final int LINE = 0xFF2B302E;
    static final int GRAPH = 0xFFB9C2BE;
    static final int BUSY = 0xFFFFB454;
    static final int LIVE = 0xFF3DD68C;
    static final int MUTED = 0xFFFF6369;

    private Look() {}

    static Paint text(String family, int color) {
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setTypeface(Typeface.create(family, Typeface.NORMAL));
        p.setFontFeatureSettings("tnum"); // digits keep their width, so numbers do not jitter
        p.setColor(color);
        return p;
    }

    /** Shortens text with an ellipsis so it fits. */
    static String fit(String s, Paint p, float width) {
        if (p.measureText(s) <= width) return s;
        int n = p.breakText(s, true, Math.max(0, width - p.measureText("…")), null);
        return s.substring(0, n).trim() + "…";
    }
}
