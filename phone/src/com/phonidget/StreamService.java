package com.phonidget;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/** Sends sound or video to the PC. A foreground service, so it keeps working with the screen off. */
abstract class StreamService extends Service {
    enum State {OFF, WAITING, REFUSED, FAILED, ON}

    /** What the panel needs to know about one stream. */
    static final class Feed {
        final String name, permission, title, notice;
        final Class<? extends StreamService> service;
        volatile State state = State.OFF;
        volatile String reason = ""; // from the PC, when it refuses
        volatile float level;        // loudness from 0 to 1, for the microphone
        Runnable listener;

        Feed(String name, String permission, String title, String notice, Class<? extends StreamService> service) {
            this.name = name;
            this.permission = permission;
            this.title = title;
            this.notice = notice;
            this.service = service;
        }

        boolean allowed(Context c) {
            return c.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
        }

        void start(Context c) { c.startForegroundService(new Intent(c, service)); }

        void stop(Context c) { c.stopService(new Intent(c, service)); }
    }

    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    final Feed feed;
    volatile boolean running;
    private final int noticeId;
    private volatile Socket socket;
    private Thread thread;

    StreamService(Feed feed, int noticeId) {
        this.feed = feed;
        this.noticeId = noticeId;
    }

    /** Captures and sends until the connection ends. Returns false if the hardware cannot be used. */
    abstract boolean send(OutputStream out) throws IOException, InterruptedException;

    /** How long to keep trying after losing the PC before switching off. */
    long giveUpAfterMs() { return Long.MAX_VALUE; }

    @Override
    public int onStartCommand(Intent intent, int flags, int id) {
        NotificationChannel channel = new NotificationChannel(feed.name, feed.title, NotificationManager.IMPORTANCE_LOW);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        startForeground(noticeId, new Notification.Builder(this, feed.name)
                .setSmallIcon(R.drawable.icon_front)
                .setContentTitle(feed.title + " is on")
                .setContentText(feed.notice)
                .setContentIntent(open)
                .build());
        if (thread == null) {
            running = true;
            show(State.WAITING);
            thread = new Thread(this::run, feed.name);
            thread.start();
        }
        return START_NOT_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        if (thread != null) thread.interrupt();
        Socket s = socket;
        if (s != null) {
            try {
                s.close();
            } catch (IOException e) {
                // Already closed.
            }
        }
        show(State.OFF);
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }

    final void show(State s) {
        MAIN.post(() -> {
            if (s != State.OFF && !running) return; // a late report from a thread that is stopping
            feed.state = s;
            if (s != State.ON) feed.level = 0;
            if (feed.listener != null) feed.listener.run();
        });
    }

    private void run() {
        long lastGood = SystemClock.elapsedRealtime();
        while (running) {
            long wait = 1000;
            try (Socket s = new Socket()) {
                socket = s;
                s.connect(new InetSocketAddress("127.0.0.1", Link.PORT), 2000);
                s.setTcpNoDelay(true);
                s.setSoTimeout(10_000);
                OutputStream out = s.getOutputStream();
                out.write(("{\"t\":\"hello\",\"app\":\"phonidget\",\"stream\":\"" + feed.name + "\"}\n").getBytes(StandardCharsets.UTF_8));
                String line = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8)).readLine();
                if (line == null) throw new IOException("closed");
                JSONObject reply = new JSONObject(line);
                if (!reply.optBoolean("ok")) {
                    feed.reason = reply.optString("why", "The PC refused");
                    show(State.REFUSED);
                    wait = Link.RETRY_MS;
                } else {
                    boolean worked;
                    try {
                        worked = send(out);
                    } finally {
                        lastGood = SystemClock.elapsedRealtime();
                    }
                    if (!worked) {
                        show(State.FAILED);
                        wait = Link.RETRY_MS;
                    }
                }
            } catch (IOException | JSONException e) {
                show(State.WAITING);
            } catch (InterruptedException e) {
                return;
            }
            try {
                Thread.sleep(wait);
                // The panel's connection shows whether the PC is there, so do not add attempts of our own.
                for (int i = 0; running && !Link.connected && i < Link.RETRY_MS / 250; i++) Thread.sleep(250);
            } catch (InterruptedException e) {
                return;
            }
            if (SystemClock.elapsedRealtime() - lastGood > giveUpAfterMs()) {
                stopSelf();
                return;
            }
        }
    }
}
