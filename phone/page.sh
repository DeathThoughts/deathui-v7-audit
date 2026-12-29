# page.py runs this inside the virtual phone before it opens a page. The arguments are the address of the server for the
# lists of updates and the name of its root certificate, or none.
place=/mnt/test
data=/data/user_de/0/com.android.settings # where Android keeps it for Settings
label() { ls -dZ "$1" | cut -d ' ' -f 1; }
over() { grep -q " $1 " /proc/self/mounts; } # is there something laid over it already?

chmod 644 $place/*.dex $place/*.zip $place/commands 2> /dev/null
chcon u:object_r:system_file:s0 $place/*
mkdir -p $data/pictures
rm -f $data/pictures/*
chown -R system:system $data
chcon -R u:object_r:system_app_data_file:s0 $data
setprop debug.choreographer.vsync false # there is no screen that could give the beat

# An app gets the list of the fonts from the system server. Here the program reads the file, which only the server may.
fonts=/system/etc/font_fallback.xml
if ! over $fonts; then
    cp $fonts $place/fonts.xml
    chmod 644 $place/fonts.xml
    chcon u:object_r:system_file:s0 $place/fonts.xml
    mount -o bind $place/fonts.xml $fonts
fi

# The step of the ROM from this repository, for page.py --new.
step=/system/bin/afterlife-update
if [ -f $place/update.sh ]; then
    over $step && umount $step
    chmod 755 $place/update.sh
    chcon "$(label $step)" $place/update.sh
    mount -o bind $place/update.sh $step
fi

# The certificates of the engine and those of Java.
if [ -n "$2" ]; then
    setprop persist.sys.afterlife.server "$1"
    for folder in /system/etc/security/cacerts /apex/com.android.conscrypt/cacerts; do
        over $folder && continue
        mkdir -p $place/roots
        cp $place/root.crt "$place/roots/$2"
        chmod 755 $place/roots
        chmod 644 "$place/roots/$2"
        chcon "$(label "$(ls $folder/* | head -n 1)")" "$place/roots/$2"
        chcon "$(label $folder)" $place/roots
        mount -o bind $place/roots $folder
    done
fi
