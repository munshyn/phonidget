package com.phonidget;

import android.Manifest;
import android.annotation.SuppressLint;
import android.hardware.camera2.CameraAccessException;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureRequest;
import android.hardware.display.DisplayManager;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Range;
import android.view.Display;
import android.view.Surface;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Collections;

/** This phone's front camera, as H.264 video. */
public final class CameraService extends StreamService {
    static final Feed FEED = new Feed("camera", Manifest.permission.CAMERA, "Webcam",
            "Sending video to your PC over USB", CameraService.class);

    private static final int WIDTH = 1280, HEIGHT = 720, FPS = 30, BITS_PER_SECOND = 8_000_000;

    private volatile boolean broken; // the camera was taken by another app, or failed

    public CameraService() { super(FEED, 2); }

    /** Survive a bumped cable, but never switch the camera on by surprise much later. */
    @Override
    long giveUpAfterMs() { return 60_000; }

    @Override
    boolean send(OutputStream out) throws IOException, InterruptedException {
        broken = false;
        HandlerThread events = new HandlerThread("camera-events");
        events.start();
        MediaCodec encoder = null;
        Surface surface = null;
        CameraDevice[] camera = new CameraDevice[1];
        try {
            CameraManager manager = getSystemService(CameraManager.class);
            String id = frontCamera(manager);
            if (id == null) return false;
            CameraCharacteristics about = manager.getCameraCharacteristics(id);
            Integer angle = about.get(CameraCharacteristics.SENSOR_ORIENTATION);

            MediaFormat format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, WIDTH, HEIGHT);
            format.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
            format.setInteger(MediaFormat.KEY_BIT_RATE, BITS_PER_SECOND);
            format.setInteger(MediaFormat.KEY_FRAME_RATE, FPS);
            format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1);
            format.setInteger(MediaFormat.KEY_PRIORITY, 0); // real time
            format.setInteger(MediaFormat.KEY_PROFILE, MediaCodecInfo.CodecProfileLevel.AVCProfileBaseline);
            format.setInteger(MediaFormat.KEY_LEVEL, MediaCodecInfo.CodecProfileLevel.AVCLevel31);
            encoder = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC);
            encoder.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            surface = encoder.createInputSurface();
            encoder.start();
            open(manager, id, about, surface, camera, new Handler(events.getLooper()));
            return pump(encoder, angle == null ? 270 : angle, out);
        } catch (CameraAccessException | SecurityException | IllegalStateException | IllegalArgumentException e) {
            return false;
        } finally {
            // Close the camera first, on its own thread, so its light goes out before anything else.
            Handler h = new Handler(events.getLooper());
            h.post(() -> {
                broken = true;
                if (camera[0] != null) camera[0].close();
            });
            events.quitSafely();
            boolean stopping = Thread.interrupted(); // or join() would not wait
            try {
                events.join(3000);
            } catch (InterruptedException e) {
                stopping = true;
            }
            if (stopping) Thread.currentThread().interrupt();
            if (encoder != null) encoder.release();
            if (surface != null) surface.release();
        }
    }

    private static String frontCamera(CameraManager manager) throws CameraAccessException {
        for (String id : manager.getCameraIdList()) {
            Integer side = manager.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING);
            if (side != null && side == CameraCharacteristics.LENS_FACING_FRONT) return id;
        }
        return null;
    }

    @SuppressLint("MissingPermission") // the panel asks before starting this service
    private void open(CameraManager manager, String id, CameraCharacteristics about, Surface surface,
                      CameraDevice[] camera, Handler handler) throws CameraAccessException {
        manager.openCamera(id, new CameraDevice.StateCallback() {
            @Override
            public void onOpened(CameraDevice device) {
                if (broken) { // switched off while it was opening
                    device.close();
                    return;
                }
                camera[0] = device;
                try {
                    CaptureRequest.Builder request = device.createCaptureRequest(CameraDevice.TEMPLATE_RECORD);
                    request.addTarget(surface);
                    request.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, new Range<>(FPS, FPS));
                    int[] focus = about.get(CameraCharacteristics.CONTROL_AF_AVAILABLE_MODES);
                    if (focus != null) {
                        for (int mode : focus) {
                            if (mode == CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_VIDEO) request.set(CaptureRequest.CONTROL_AF_MODE, mode);
                        }
                    }
                    device.createCaptureSession(Collections.singletonList(surface), new CameraCaptureSession.StateCallback() {
                        @Override
                        public void onConfigured(CameraCaptureSession session) {
                            try {
                                session.setRepeatingRequest(request.build(), null, handler);
                            } catch (CameraAccessException | IllegalStateException e) {
                                broken = true;
                            }
                        }

                        @Override
                        public void onConfigureFailed(CameraCaptureSession session) { broken = true; }
                    }, handler);
                } catch (CameraAccessException | IllegalStateException e) {
                    broken = true;
                }
            }

            @Override
            public void onDisconnected(CameraDevice device) { fail(device); }

            @Override
            public void onError(CameraDevice device, int error) { fail(device); }

            private void fail(CameraDevice device) {
                broken = true;
                camera[0] = null;
                device.close();
            }
        }, handler);
    }

    /** Moves finished video from the encoder to the PC. */
    private boolean pump(MediaCodec encoder, int cameraAngle, OutputStream out) throws IOException {
        Display display = getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY);
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        byte[] packet = new byte[256 * 1024];
        long lastPicture = System.nanoTime();
        boolean on = false;
        while (running) {
            int index = encoder.dequeueOutputBuffer(info, 200_000);
            if (broken) return false;
            if (index < 0) {
                if (System.nanoTime() - lastPicture > 5_000_000_000L) return false;
                continue;
            }
            ByteBuffer data = encoder.getOutputBuffer(index);
            if (data != null && info.size > 0) {
                boolean picture = (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0;
                long age = picture ? Math.max(0, Math.min(65535, (System.nanoTime() / 1000 - info.presentationTimeUs) / 1000)) : 0;
                boolean upsideDown = (cameraAngle + display.getRotation() * 90) % 360 == 180;
                int length = 7 + info.size;
                if (packet.length < length) packet = new byte[length * 2];
                ByteBuffer.wrap(packet).order(ByteOrder.LITTLE_ENDIAN)
                        .putInt(info.size).put((byte) (upsideDown ? 1 : 0)).putShort((short) age);
                data.position(info.offset);
                data.get(packet, 7, info.size);
                out.write(packet, 0, length);
                if (picture) {
                    lastPicture = System.nanoTime();
                    if (!on) {
                        on = true;
                        show(State.ON);
                    }
                }
            }
            encoder.releaseOutputBuffer(index, false);
        }
        return true;
    }
}
