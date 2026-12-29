# Installs a zip in the recovery of the virtual phone as the Install button does: it runs the program inside the zip.
# Then it compares the firmware of the slots with the command of docs/A55X-RECOVERY-BUILDS.md.
#
#   start.py NAME --disk DIR --kernel Image --recovery phone/recovery-zip.sh --with phonetest/test.zip=FILE
. /phonetest/functions.sh
zip=/phonetest/test.zip

compare_slots() {
    (
        cd /dev/block/by-name; for a in *_a; do p=${a%_a}; case $p in boot|dtbo|init_boot|vbmeta|vbmeta_system|vendor_boot) continue;; esac; cmp -s $a ${p}_b && echo $p same || echo $p DIFFERENT; done
    ) > /tmp/slots 2>&1
    say "$1 same: $(sed -n 's/ same$//p' /tmp/slots | tr '\n' ' ')| different: $(sed -n 's/ DIFFERENT$//p' /tmp/slots | tr '\n' ' ')"
    grep -vE ' (same|DIFFERENT)$' /tmp/slots | head -n 3 | while read -r line; do say "problem: $line"; done
}

say "recovery from slot $slot, zip $(sha256sum < $zip | cut -c 1-8)"
compare_slots before:
unzip -p $zip META-INF/com/google/android/update-binary > /tmp/update-binary
chmod 755 /tmp/update-binary
/tmp/update-binary 3 1 $zip > /tmp/zip.log 2>&1
code=$?
sed -n 's/^ui_print \(.*[^ ].*\)/\1/p' /tmp/zip.log | while read -r line; do say "> $line"; done
say "the zip ended with $code"
compare_slots after:
finish "the recovery is done"
