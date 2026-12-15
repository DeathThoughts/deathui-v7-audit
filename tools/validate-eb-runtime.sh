#!/usr/bin/env bash
# Host-side ADB runtime compatibility capture for consenting A55 testers.
# Read-only, no root requirement, no flashing, no settings changes or log clearing.
set -euo pipefail
command -v adb >/dev/null || { echo "ADB is required" >&2; exit 1; }
out="deathui-eb-runtime-$(date +%Y%m%d-%H%M%S)"
seconds=45
if (( $# >= 1 )); then out="$1"; fi
if (( $# >= 2 )); then seconds="$2"; fi
[[ "$seconds" =~ ^[0-9]+$ ]] && (( seconds >= 15 && seconds <= 180 )) || { echo "Sample duration must be 15-180 seconds" >&2; exit 1; }
umask 077
mkdir "$out"
adb get-state | grep -qx device
model="$(adb shell getprop ro.product.vendor.model | tr -d '\r')"
case "$model" in SM-A556E|SM-A556B) ;; *) echo "Unsupported vendor model: $model" >&2; exit 1;; esac
printf '%s\n' "$model" > "$out/model.txt"
capture() {
    local name="$1"; shift
    local rc=0
    adb shell "$@" > "$out/$name.txt" 2>&1 || rc=$?
    printf '%s %s\n' "$name" "$rc" >> "$out/capture-status.txt"
}
capture identity 'getprop ro.product.vendor.model; getprop ro.build.version.incremental; getprop ro.vendor.build.version.incremental; getprop ro.build.version.sdk; getenforce; sha256sum /system/etc/vintf/compatibility_matrix.device.xml'
capture apex 'cmd apexservice list --active 2>/dev/null | grep -Ei "com.android.bt|com.android.runtime|com.android.art|com.android.os.statsd"'
capture hal-services 'service list | grep -Ei "sysinput|bluetooth.audio|audio.policy|gnss|snap"'
capture offload 'getprop ro.bluetooth.a2dp_offload.supported; getprop persist.bluetooth.a2dp_offload.disabled'
capture vintf 'if command -v checkvintf >/dev/null; then checkvintf --check-compat; else echo "checkvintf unavailable"; exit 127; fi'
snapshot() {
    local phase="$1"
    capture "audio-policy-$phase" 'dumpsys media.audio_policy'
    capture "audio-flinger-$phase" 'dumpsys media.audio_flinger'
    capture "sysinput-$phase" 'dumpsys input | grep -Ei "Device [0-9]+:|Enabled:|Sources:|KeyboardType:|Motion Ranges:|Touch Input Mapper|DeviceType:"'
    capture "bluetooth-$phase" 'dumpsys bluetooth_manager | grep -Ei "A2dp|A2DP|codec|offload|audio state|connection state|active device"'
}
snapshot before
echo "For the next $seconds seconds, play non-private audio through a paired Bluetooth headset and exercise touch input. Note any failures."
since="$(adb shell 'date "+%m-%d %H:%M:%S.000"' | tr -d '\r')"
sleep "$seconds"
adb logcat -b main -b system -b crash -v threadtime -d -T "$since" 2>"$out/logcat-status.txt" |
    grep -Ei 'A2DP|BluetoothAudio|libbluetooth_jni|libScalable_Encoder|audio_policy|AudioFlinger|AudioPolicyManager|ISehSysInput|SemInputDevice|UNKNOWN_TRANSACTION|BadParcelableException|Parcel.*(error|exception)|cannot locate symbol|dlopen failed|linker.*(not found|namespace)' > "$out/compat-live.txt" || true
snapshot after
echo "Capture stored in $out"
echo "Review and redact addresses, account details, media metadata and unrelated app data before sharing."
echo "Record whether media played audibly, touch worked, and whether each problem existed before this test."
