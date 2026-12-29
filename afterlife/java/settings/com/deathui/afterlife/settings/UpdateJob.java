package com.deathui.afterlife.settings;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.util.Log;

/**
 * What the updates need while nobody looks at their page: one look at the list a day, and somebody who tells the person
 * when an installation is done. Android runs both as jobs of the Settings app. A job also keeps the phone awake, which
 * the engine does not do by itself.
 *
 * A job needs a service in the app's manifest, and Samsung's stays as it is. So they use one that is there already and
 * does nothing on an A55: the job of the satellite button (see UpdateHook).
 */
public final class UpdateJob {
    /** Samsung's own numbers are small. */
    private static final int DAILY = 0x0dea7401, FOLLOW = 0x0dea7402;
    private static final String SERVICE = "com.android.settings.network.telephony.satellite.quicksettings.SatelliteEligibilityJobService";
    private static final long DAY = 24 * 60 * 60_000L, SOME_HOURS = 8 * 60 * 60_000L, POLL_MS = 1000;

    private static Runnable teller;

    private UpdateJob() {}

    /** After every start of the phone, and when the person changes the switch. */
    public static void plan(Context ctx) {
        JobScheduler jobs = ctx.getSystemService(JobScheduler.class);
        Updates updates = Updates.get(ctx);
        if (!updates.daily()) {
            jobs.cancel(DAILY);
        } else if (jobs.getPendingJob(DAILY) == null) {
            jobs.schedule(new JobInfo.Builder(DAILY, new ComponentName(ctx, SERVICE)).setPeriodic(DAY, SOME_HOURS)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
        }
        // An update that was going on when the phone went off, or one that waited for this start.
        if (updates.doing() != 0) follow(ctx);
        if (updates.arrived()) UpdateNews.arrived(ctx);
    }

    static void follow(Context ctx) {
        try {
            ctx.getSystemService(JobScheduler.class).schedule(new JobInfo.Builder(FOLLOW, new ComponentName(ctx, SERVICE)).setOverrideDeadline(0).build());
        } catch (RuntimeException e) { // the update goes on all the same
            Log.w("Afterlife", "nobody tells about the update", e);
        }
    }

    public static boolean isOurs(JobParameters job) {
        return job.getJobId() == DAILY || job.getJobId() == FOLLOW;
    }

    public static boolean start(final JobService service, final JobParameters job) {
        final Updates updates = Updates.get(service);
        if (job.getJobId() == DAILY) {
            updates.look(new Runnable() {
                @Override public void run() {
                    if (updates.tellsNow()) UpdateNews.offer(service, updates);
                    service.jobFinished(job, false);
                }
            });
            return true;
        }
        teller = new Runnable() {
            @Override public void run() {
                if (teller != this) return;
                boolean more = false;
                try {
                    more = UpdateNews.follow(service, updates);
                } catch (RuntimeException e) {
                    Log.w("Afterlife", "nobody tells about the update", e);
                }
                if (more) service.getMainThreadHandler().postDelayed(this, POLL_MS);
                else service.jobFinished(job, false);
            }
        };
        service.getMainThreadHandler().post(teller);
        return true;
    }

    /** Android ends the job early. The engine goes on by itself, so only the telling has to begin again later. */
    public static boolean stop(JobParameters job) {
        if (job.getJobId() == FOLLOW) teller = null;
        return job.getJobId() == FOLLOW;
    }
}
