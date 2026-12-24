package com.phonidget;

import android.app.Activity;
import android.app.KeyguardManager;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Point;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;

import org.json.JSONObject;

public final class MainActivity extends Activity implements Link.Listener {
    /** Without a PC there is nothing to watch, so let the screen sleep. */
    private static final long SLEEP_AFTER_MS = 60_000;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable allowSleep = () -> getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    private final Runnable shift = this::shiftPixels;
    private Link link;
    private LinearLayout root;
    private StatsView stats;
    private DiscordView discord;
    private AppsPage apps;
    private MicButton mic;
    private FeedButton phoneMic, webcam;
    private SharedPreferences saved;
    private boolean connected;
    private int shiftStep;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        // Readable before the first unlock after a restart, like the rest of the panel.
        saved = createDeviceProtectedStorageContext().getSharedPreferences("panel", MODE_PRIVATE);
        stats = new StatsView(this);
        mic = new MicButton(this);
        mic.setOnClickListener(v -> {
            if (mic.state() == MicButton.State.LIVE) link.setMicMuted(true);
            else if (mic.state() == MicButton.State.MUTED) link.setMicMuted(false);
        });
        phoneMic = new FeedButton(this, MicService.FEED);
        phoneMic.setOnClickListener(v -> toggle(MicService.FEED, phoneMic));
        webcam = new FeedButton(this, CameraService.FEED);
        webcam.setOnClickListener(v -> toggle(CameraService.FEED, webcam));
        LinearLayout side = new LinearLayout(this);
        side.setOrientation(LinearLayout.VERTICAL);
        addPart(side, new View(this), 6);
        addPart(side, mic, 44);
        addPart(side, new View(this), 3);
        addPart(side, phoneMic, 19);
        addPart(side, new View(this), 3);
        addPart(side, webcam, 19);
        addPart(side, new View(this), 6);
        root = new LinearLayout(this);
        root.setBackgroundColor(0xFF000000);
        discord = new DiscordView(this);
        discord.setOnClickListener(v -> link.clearDiscord());
        LinearLayout lower = new LinearLayout(this);
        addPart(lower, opensApps("Busiest apps", false), 25); // StatsView draws them here
        addPart(lower, discord, 41);
        LinearLayout over = new LinearLayout(this);
        over.setOrientation(LinearLayout.VERTICAL);
        LinearLayout meters = new LinearLayout(this);
        addPart(meters, opensApps("CPU", false), 1);
        addPart(meters, opensApps("GPU", false), 1);
        addPart(meters, opensApps("RAM", true), 1);
        addPart(over, new View(this), 34);
        addPart(over, meters, 32);
        addPart(over, lower, 34);
        FrameLayout left = new FrameLayout(this);
        left.addView(stats);
        left.addView(over);
        Point screen = new Point();
        getWindowManager().getDefaultDisplay().getRealSize(screen);
        apps = new AppsPage(this, Math.min(screen.x, screen.y), () -> apps.close());
        left.addView(apps);
        addPart(root, left, 66);
        addPart(root, side, 31);
        addPart(root, new View(this), 3);
        setContentView(root);
        handler.postDelayed(allowSleep, SLEEP_AFTER_MS);
        handler.postDelayed(shift, 60_000);
        link = new Link(this);
    }

    /** An invisible button over a part of the PC load. */
    private View opensApps(String name, boolean byMemory) {
        View part = new View(this);
        part.setContentDescription(name + ". Tap for all apps");
        part.setOnClickListener(v -> {
            if (!connected) return;
            v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
            apps.open(byMemory);
            link.askForApps();
        });
        return part;
    }

    @Override
    public void onBackPressed() {
        if (apps.isOpen()) apps.close();
        else super.onBackPressed();
    }

    private static void addPart(LinearLayout box, View part, float share) {
        boolean across = box.getOrientation() == LinearLayout.HORIZONTAL;
        int full = LinearLayout.LayoutParams.MATCH_PARENT;
        box.addView(part, new LinearLayout.LayoutParams(across ? 0 : full, across ? full : 0, share));
    }

    private void toggle(StreamService.Feed feed, FeedButton button) {
        if (feed.state != StreamService.State.OFF) {
            remember(feed, false);
            feed.stop(this);
        } else if (feed.allowed(this)) {
            remember(feed, true);
            feed.start(this);
        } else if (getSystemService(KeyguardManager.class).isKeyguardLocked()) {
            // Android cannot ask for permission on top of the lock screen.
            button.setProblem("Unlock the phone first");
            getSystemService(KeyguardManager.class).requestDismissKeyguard(this, new KeyguardManager.KeyguardDismissCallback() {
                @Override
                public void onDismissSucceeded() { ask(feed); }
            });
        } else {
            ask(feed);
        }
    }

    /** The microphone comes back on by itself next time. The camera never does. */
    private void remember(StreamService.Feed feed, boolean on) {
        if (feed == MicService.FEED) saved.edit().putBoolean("phoneMic", on).apply();
    }

    private void ask(StreamService.Feed feed) {
        requestPermissions(new String[]{feed.permission}, feed == MicService.FEED ? 1 : 2);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        if (results.length == 0) return; // the question was interrupted
        StreamService.Feed feed = code == 1 ? MicService.FEED : CameraService.FEED;
        FeedButton button = code == 1 ? phoneMic : webcam;
        boolean yes = results[0] == PackageManager.PERMISSION_GRANTED;
        button.setProblem(yes ? "" : "Allow it in Android settings");
        if (yes && feed.state == StreamService.State.OFF) toggle(feed, button);
    }

    /** The PC program opens the panel when it starts. */
    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (!connected) link.retryNow();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (CameraService.FEED.allowed(this)) webcam.setProblem("");
        if (MicService.FEED.allowed(this)) {
            phoneMic.setProblem("");
            if (saved.getBoolean("phoneMic", false) && MicService.FEED.state == StreamService.State.OFF) MicService.FEED.start(this);
        }
    }

    @Override
    public void onMessage(JSONObject m) {
        if (!connected) {
            connected = true;
            handler.removeCallbacks(allowSleep);
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
        String type = m.optString("t");
        if (type.equals("stats")) {
            stats.update(m);
            apps.totals(m);
            if (apps.isOpen()) link.askForApps();
        } else if (type.equals("apps")) apps.update(m);
        else if (type.equals("mic")) mic.update(m);
        else if (type.equals("discord")) discord.update(m);
    }

    @Override
    public void onDisconnected() {
        if (!connected) return;
        connected = false;
        stats.disconnected();
        apps.close();
        discord.update(null);
        mic.disconnected();
        handler.postDelayed(allowSleep, SLEEP_AFTER_MS);
    }

    /** Move everything a few pixels each minute, so a still picture does not burn into the OLED screen. */
    private void shiftPixels() {
        shiftStep++;
        double angle = shiftStep * 2.4;
        float reach = 5 * getResources().getDisplayMetrics().density;
        root.setTranslationX((float) (Math.cos(angle) * reach));
        root.setTranslationY((float) (Math.sin(angle) * reach));
        handler.postDelayed(shift, 60_000);
    }

    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused) {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        MicService.FEED.listener = null;
        CameraService.FEED.listener = null;
        link.close();
        super.onDestroy();
    }
}
