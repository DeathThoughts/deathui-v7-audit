# Runs inside the virtual phone and keeps it on: shell.py gets a root shell there. Start it with start.py --shell.
# Among the files of the disk there can be ksud, the libksud.so of the root app that fits the kernel. With it a script
# can take the rights of an app: /data/adb/ksu/bin/su -Z u:r:system_app:s0 1000 -c '...'
. /metadata/test/functions.sh
network || finish "no network card"
complete_start
if [ -f $files/ksud ]; then
    mkdir -p /data/adb/ksu/bin
    cp $files/ksud /data/adb/ksud
    chmod 755 /data/adb/ksud
    ln -sf /data/adb/ksud /data/adb/ksu/bin/su
    /data/adb/ksud debug mark refresh > /dev/null 2>&1
fi
# A place for programs. What lies in /metadata cannot run with other rights.
mkdir -p /mnt/test
mount -t tmpfs tmpfs /mnt/test
chmod 755 /mnt/test
chcon u:object_r:system_file:s0 /mnt/test
say "ready for shell.py"
while true; do
    nc -s 0.0.0.0 -p 5555 -L sh 2>&1
    sleep 1
done
