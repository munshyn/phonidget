package com.phonidget;

import android.os.Handler;
import android.os.Looper;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Keeps a connection to the PC. adb carries this phone-local port to the PC over the USB cable. */
final class Link {
    interface Listener {
        void onMessage(JSONObject message);
        void onDisconnected();
    }

    static final int PORT = 8777;

    /**
     * When the PC program is closed, every attempt blocks adb on the PC for about 2 seconds. Trying
     * often would choke it, so wait longer. Starting the PC program calls retryNow().
     */
    static final int RETRY_MS = 10_000;

    static volatile boolean connected;

    private final Object pause = new Object();
    private boolean retry;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService sender = Executors.newSingleThreadExecutor();
    private final Listener listener;
    private volatile Socket socket;
    private volatile boolean open = true;

    Link(Listener listener) {
        this.listener = listener;
        new Thread(this::run, "pc-link").start();
    }

    private void run() {
        while (open) {
            try (Socket s = new Socket()) {
                s.connect(new InetSocketAddress("127.0.0.1", PORT), 2000);
                s.setTcpNoDelay(true);
                s.setSoTimeout(6000); // the PC sends something every second
                s.getOutputStream().write("{\"t\":\"hello\",\"app\":\"phonidget\"}\n".getBytes(StandardCharsets.UTF_8));
                socket = s;
                BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
                String line;
                while (open && (line = in.readLine()) != null) {
                    JSONObject message = new JSONObject(line);
                    connected = true;
                    main.post(() -> { if (open) listener.onMessage(message); });
                }
            } catch (IOException | JSONException e) {
                // Cable out, PC asleep or program closed: wait and try again.
            }
            boolean dropped = connected;
            connected = false;
            socket = null;
            main.post(() -> { if (open) listener.onDisconnected(); });
            synchronized (pause) {
                try {
                    if (open && !retry) pause.wait(dropped ? 1000 : RETRY_MS);
                } catch (InterruptedException e) {
                    return;
                }
                retry = false;
            }
        }
    }

    void setMicMuted(boolean mute) { send("{\"t\":\"mic\",\"mute\":" + mute + "}\n"); }

    void clearDiscord() { send("{\"t\":\"clearDiscord\"}\n"); }

    /** The PC answers with every running app. */
    void askForApps() { send("{\"t\":\"apps\"}\n"); }

    private void send(String line) {
        sender.execute(() -> {
            Socket s = socket;
            if (s == null) return;
            try {
                OutputStream out = s.getOutputStream();
                out.write(line.getBytes(StandardCharsets.UTF_8));
            } catch (IOException e) {
                // The reading side notices and reconnects.
            }
        });
    }

    void retryNow() {
        synchronized (pause) {
            retry = true;
            pause.notifyAll();
        }
    }

    void close() {
        open = false;
        retryNow();
        sender.shutdown();
        Socket s = socket;
        if (s != null) {
            try {
                s.close();
            } catch (IOException e) {
                // Already closed.
            }
        }
    }
}
