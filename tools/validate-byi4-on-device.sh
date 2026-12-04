#!/system/bin/sh
# Read-only diagnostics. Run from Termux with root. No log buffers are cleared.
set -u
out="${1:-/sdcard/Download/deathui9-validation-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$out" || exit 1
if [ "$(id -u)" != 0 ]; then
    echo "Run this script with su" >&2
    exit 1
fi
capture() {
    name="$1"; shift
    "$@" > "$out/$name.txt" 2>&1
}
capture build sh -c 'getprop ro.build.fingerprint; getprop ro.build.version.incremental; getprop ro.vendor.build.fingerprint; getprop ro.boot.slot_suffix; getenforce; uptime; sha256sum /system/cameradata/camera-feature.xml /system/framework/framework.jar /system/etc/floating_feature.xml /system/etc/vintf/manifest.xml'
capture sdhms-process-start sh -c 'date; pidof com.sec.android.sdhms; ps -A -Z | grep -F com.sec.android.sdhms'
capture sdhms-exit dumpsys activity exit-info com.sec.android.sdhms
capture thermal dumpsys thermalservice
capture nfc dumpsys nfc
capture nfc-bootclasspath sh -c 'ls -lZ /apex/com.android.nfcservices/javalib/framework-nfc.jar; sha256sum /apex/com.android.nfcservices/javalib/framework-nfc.jar'
capture apex sh -c 'cmd apexservice list --active || dumpsys apexservice'
capture wifi-capabilities sh -c 'cmd wifi status; cmd wifi get-country-code'
capture network-before dumpsys connectivity
capture hotspot-tethering dumpsys tethering
capture bluetooth-offload sh -c 'getprop ro.bluetooth.a2dp_offload.supported; getprop persist.bluetooth.a2dp_offload.disabled'
capture bluetooth-profiles dumpsys bluetooth_manager
capture audio-routing dumpsys media.audio_policy
capture display dumpsys display
capture camera dumpsys media.camera
capture quick-settings settings --user current get secure sysui_qs_tiles
capture health-launcher cmd package resolve-activity --brief --user 0 -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -p com.sec.android.app.shealth
capture health-exit dumpsys activity exit-info com.sec.android.app.shealth
capture kg-context sh -c 'getent passwd 5959; ps -A -Z | grep -Ei "knoxguard|kgclient|vendor_kg|kg_app"; service list | grep -Ei "kg30|tlc[.]kg"; lshal 2>/dev/null | grep -Ei "kg30|tlc[.]kg"'
capture vintf sh -c 'if command -v checkvintf >/dev/null; then checkvintf --check-compat; elif command -v vintf >/dev/null; then vintf --check-compat; else echo "No VINTF command found"; fi'
# Sample new events without erasing existing evidence.
echo "Sampling compatibility events for 45 seconds. Reproduce the issue now, or leave the phone idle for a baseline."
since="$(date '+%m-%d %H:%M:%S.000')"
sleep 45
logcat -b main -b system -b crash -v threadtime -d -T "$since" 2>"$out/logcat-errors.txt" |
    grep -Ei 'SDHMS|OverheatComplexType|SiopExpression|ThermalService|NfcOemExtension|NFCEE|CellBroadcast|kg30|tlc[.]kg|avc: denied|CameraService|MediaRecorder|CCodec|SRIB|photoretouching|JPEG|SoftAp|hostapd|Tethering|A2DP|BluetoothAudioHal|NsdPicker|_googlecast[.]_tcp' > "$out/compat-live.txt"
logcat -b main -b system -b radio -v threadtime -d -T "$since" 2>"$out/network-logcat-errors.txt" |
    grep -Ei 'ConnectivityService|NetworkMonitor|DnsResolver|DataNetwork|DcTracker|SoftAp|hostapd|Tethering|UpstreamNetworkMonitor' > "$out/network-live.txt"
capture network-after dumpsys connectivity
capture hotspot-tethering-after dumpsys tethering
capture camera-after dumpsys media.camera
capture sdhms-process-end sh -c 'date; pidof com.sec.android.sdhms; ps -A -Z | grep -F com.sec.android.sdhms'
capture sdhms-exit-after dumpsys activity exit-info com.sec.android.sdhms
echo "Results: $out"
echo "Inspect for identifiers and private data before sharing. A clean sample is not a full hardware validation."
