/* Runs between the two start stages of Android on the virtual phone. start.py lets the first stage start this program
 * instead of /system/bin/init. It lays the changed start script over the system's own, which is read-only, and goes on
 * as usual. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <unistd.h>

int main(int count, char **arguments)
{
	const char *script = "/metadata/test/init.rc", *place = "/system/etc/init/hw/init.rc";
	int log = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);

	dprintf(log, "<4>@phone the first stage is over\n");
	if (mount(script, place, NULL, MS_BIND, NULL))
		dprintf(log, "<4>@phone cannot change the start script: %s\n", strerror(errno));
	execl("/system/bin/init", "/system/bin/init", count > 1 ? arguments[1] : NULL, (char *)NULL);
	dprintf(log, "<4>@phone cannot go on: %s\n", strerror(errno));
	return 1;
}
