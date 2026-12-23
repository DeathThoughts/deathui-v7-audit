package com.deathui.afterlife.hooks;

import android.app.ActivityThread;
import android.content.Context;
import android.content.res.AssetFileDescriptor;
import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.util.Log;

/**
 * The sound of the phone's start. The file is part of the Settings app, so the image needs no new file
 * and nothing of Samsung's own boot sound code changes. It plays as a system sound: a phone on silent
 * or vibrate stays quiet.
 */
final class BootSound {
    private static final String FILE = "afterlife/start.wav";
    private static MediaPlayer player; // kept until the end, or the sound would stop half way

    private BootSound() {}

    static void play() {
        try {
            Context system = ActivityThread.currentActivityThread().getSystemContext();
            Context settings = system.createPackageContext("com.android.settings", 0);
            player = new MediaPlayer();
            player.setAudioAttributes(new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build());
            player.setOnCompletionListener(new MediaPlayer.OnCompletionListener() {
                @Override public void onCompletion(MediaPlayer done) {
                    done.release();
                    player = null;
                }
            });
            try (AssetFileDescriptor sound = settings.getAssets().openFd(FILE)) {
                player.setDataSource(sound);
            }
            player.prepare();
            player.start();
        } catch (Exception e) {
            Log.w("Afterlife", "no boot sound", e);
        }
    }
}
