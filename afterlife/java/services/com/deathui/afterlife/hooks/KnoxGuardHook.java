package com.deathui.afterlife.hooks;

/**
 * Knox Guard does not start. This is not a switch.
 *
 * <p>Its service waits for a HAL that the A55 does not have, 25 seconds and three times, and holds up every start for
 * that long. Its app cannot start here either. The start of the system asks one thing before it starts the service:
 * whether this is Samsung's factory build, which has no Knox Guard. Here the answer to that one question is yes. What
 * asks for the service later finds none, and KnoxGuardManager has an answer for that in each of its methods.
 */
public final class KnoxGuardHook {
    private KnoxGuardHook() {}

    public static boolean isFactoryBinary() {
        return true;
    }
}
