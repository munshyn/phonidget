package com.phonidget;

import android.Manifest;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.AudioTimestamp;
import android.media.MediaRecorder;
import android.os.Process;

import java.io.IOException;
import java.io.OutputStream;

/** This phone's video recording microphone, sent as it is: call apps do their own processing. */
public final class MicService extends StreamService {
    static final Feed FEED = new Feed("mic", Manifest.permission.RECORD_AUDIO, "Phone mic",
            "Sending sound to your PC over USB", MicService.class);

    private static final int RATE = 48000;
    private static final int FRAMES = 240; // 5 ms per packet

    public MicService() { super(FEED, 1); }

    @Override
    boolean send(OutputStream out) throws IOException {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO);
        int smallest = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        AudioRecord mic;
        try {
            mic = new AudioRecord(MediaRecorder.AudioSource.CAMCORDER, RATE, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(smallest, FRAMES * 2 * 8));
        } catch (IllegalArgumentException | SecurityException e) {
            return false;
        }
        try {
            if (mic.getState() != AudioRecord.STATE_INITIALIZED) return false;
            mic.startRecording();
            short[] sound = new short[FRAMES];
            byte[] packet = new byte[2 + FRAMES * 2];
            AudioTimestamp stamp = new AudioTimestamp();
            long sent = 0;
            boolean on = false;
            while (running) {
                if (mic.read(sound, 0, FRAMES) != FRAMES) return false;
                if (!on) {
                    on = true;
                    show(State.ON);
                }
                // How long ago the first sample reached the microphone, in 0.1 ms.
                int age = 0;
                if (mic.getTimestamp(stamp, AudioTimestamp.TIMEBASE_MONOTONIC) == AudioRecord.SUCCESS) {
                    long heard = stamp.nanoTime + (sent - stamp.framePosition) * 1_000_000_000L / RATE;
                    age = (int) Math.max(0, Math.min(65535, (System.nanoTime() - heard) / 100_000));
                }
                sent += FRAMES;
                packet[0] = (byte) age;
                packet[1] = (byte) (age >> 8);
                int peak = 0;
                for (int i = 0; i < FRAMES; i++) {
                    packet[2 + i * 2] = (byte) sound[i];
                    packet[3 + i * 2] = (byte) (sound[i] >> 8);
                    peak = Math.max(peak, Math.abs(sound[i]));
                }
                feed.level = Math.max(peak / 32768f, feed.level * 0.97f);
                out.write(packet);
            }
            return true;
        } catch (IllegalStateException e) {
            return false;
        } finally {
            mic.release();
        }
    }
}
