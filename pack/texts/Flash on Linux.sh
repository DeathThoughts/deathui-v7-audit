#!/usr/bin/env bash
# Installs @NAME@ from a PC, with the phone in the fastboot mode of the recovery.
cd "$(dirname "$0")" || exit 1
PATH=$PATH:$PWD

refuse() {
    printf '\n%s\nNothing on the phone was changed.\n' "$1"
    exit 1
}

# Asks the phone for a variable. fastboot prints "name: value" to its error output.
read_from_phone() {
    fastboot getvar "$1" 2>&1 | tr -d '\r' | sed -n "s/^$1: *//p"
}

check() {
    local sum
    if command -v sha256sum > /dev/null; then
        sum=$(sha256sum < "$1")
    else
        sum=$(shasum -a 256 < "$1")
    fi
    [[ ${sum%% *} == "$2" ]] || refuse "This file is missing or damaged. Extract the pack again: $1"
}

write() {
    if ! fastboot flash "$1" "$2"; then
        printf '\n%s\n' 'fastboot stopped with the error above. Do not restart the phone to the system: run this file again.'
        exit 1
    fi
}

echo '@NAME@'
echo
command -v fastboot > /dev/null || refuse 'fastboot was not found. Install it, for example with: sudo apt install fastboot'

echo 'In the recovery, choose Reboot, then Fastboot. Waiting for the phone...'
echo 'If nothing happens, run this file with sudo.'
[[ $(read_from_phone product) == a55x ]] || refuse 'This phone is not a Galaxy A55.'
[[ $(read_from_phone is-userspace) == yes ]] || refuse 'The phone is not in the fastboot mode of the recovery.'
firmware=$(read_from_phone version-bootloader)
case $firmware in
@MODELS@
    *) refuse "DeathUI needs the firmware @FIRMWARE@, and this phone has $firmware. Install it with Odin first." ;;
esac
echo "Phone: $model, $firmware"

# Another ROM can have replaced this partition, and DeathUI does not start with a foreign one.
product=$(read_from_phone "partition-size:product_$(read_from_phone current-slot)" | tr A-F a-f)
[[ $product == "$stock_product" ]] ||
    refuse "The product partition is not the one of $firmware. Install the full stock firmware with Odin first."

echo 'Checking the images. This can take a minute...'
check "$vendor" "$vendor_sum"
check '@SYSTEM@' @SYSTEM_SHA256@

echo
echo 'Writing DeathUI. Keep the cable connected.'
echo 'The message "Invalid sparse file format at header magic" is normal.'
write vendor "$vendor"
write system '@SYSTEM@'

echo
echo 'DeathUI is installed. Now go back to the recovery on the phone.'
echo 'If you came from stock or another ROM, do Format Data there. Then restart to the system.'
