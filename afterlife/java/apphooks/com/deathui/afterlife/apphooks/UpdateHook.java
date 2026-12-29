package com.deathui.afterlife.apphooks;

import android.app.job.JobParameters;
import android.content.Context;
import android.content.Intent;
import android.os.UserHandle;
import android.util.Log;
import com.android.settings.network.telephony.satellite.quicksettings.SatelliteEligibilityJobService;
import com.android.settings.network.telephony.satellite.quicksettings.SatelliteTileStateReceiver;
import com.deathui.afterlife.settings.UpdateJob;

/**
 * The background work of the updates. A job needs a service that the app's manifest names, and that file stays as Samsung
 * made it. The job service and the receiver of the satellite button fit: Android starts the receiver after every start of
 * the phone, and both do nothing on a phone without satellites.
 */
public final class UpdateHook {
    private UpdateHook() {}

    public static boolean onStartJob(SatelliteEligibilityJobService self, JobParameters job) {
        return UpdateJob.isOurs(job) ? UpdateJob.start(self, job) : self.real$onStartJob(job);
    }

    public static boolean onStopJob(SatelliteEligibilityJobService self, JobParameters job) {
        return UpdateJob.isOurs(job) ? UpdateJob.stop(job) : self.real$onStopJob(job);
    }

    public static void onReceive(SatelliteTileStateReceiver self, Context ctx, Intent intent) {
        // Android tells it about other things as well.
        if (UserHandle.myUserId() != UserHandle.USER_SYSTEM || !Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) return;
        try {
            UpdateJob.plan(ctx);
        } catch (RuntimeException e) {
            Log.w("Afterlife", "nobody looks for updates", e);
        }
    }
}
