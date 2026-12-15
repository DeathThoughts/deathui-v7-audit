#!/usr/bin/env bash
# Read-only host-side ADB diagnostic and guided functional suite.
# No root, setting changes, log clearing, flashing, calls or purchases.
set -euo pipefail
umask 077
out="deathui-eb-runtime-$(date +%Y%m%d-%H%M%S)"
mode=guided
if (( $# >= 1 )); then out="$1"; fi
if (( $# >= 2 )); then mode="$2"; fi
[[ "$mode" == guided || "$mode" == auto ]] || { echo "Usage: $0 [new-output-directory] [guided|auto]" >&2; exit 2; }
for tool in adb python3 timeout; do command -v "$tool" >/dev/null || { echo "$tool required" >&2; exit 2; }; done
[[ "$mode" == auto || -t 0 ]] || { echo "Use auto in a noninteractive terminal." >&2; exit 2; }
timeout 15 adb get-state | grep -qx device
model="$(timeout 15 adb shell getprop ro.product.vendor.model | tr -d '\r')"
case "$model" in SM-A556E|SM-A556B) ;; *) echo "Unsupported vendor model: $model" >&2; exit 2;; esac
mkdir -p "$(dirname "$out")"
mkdir "$out"
printf '%s\n' "$model" > "$out/model.txt"
printf 'test\tstatus\tevidence\n' > "$out/results.tsv"
printf 'capture\texit_code\n' > "$out/capture-status.tsv"
result() { printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$out/results.tsv"; printf '%-28s %-12s %s\n' "$1" "$2" "$3"; }
capture() {
    local name="$1" rc=0; shift
    timeout 30 adb shell "$@" > "$out/$name.txt" 2>&1 || rc=$?
    printf '%s\t%s\n' "$name" "$rc" >> "$out/capture-status.tsv"
    return "$rc"
}
collect() { capture "$@" || true; }
status_capture() {
    local name="$1" pattern="$2" cmd="$3"
    if capture "$name" "$cmd"; then
        if grep -Eiq "$pattern" "$out/$name.txt"; then result "$name" PASS "Diagnostic evidence present; not a hardware functional pass."
        else result "$name" WARNING "Expected diagnostic evidence not found."; fi
    else result "$name" WARNING "Capture unavailable or timed out."; fi
}
collect identity 'getprop ro.product.vendor.model; getprop ro.build.version.incremental; getprop ro.vendor.build.version.incremental; getprop ro.build.version.sdk; getprop ro.build.version.security_patch; uptime; sha256sum /system/etc/vintf/compatibility_matrix.device.xml'
result model PASS "$model (vendor property; not proof of hardware identity)"
if capture selinux getenforce; then
    if grep -qx Enforcing <(tr -d '\r' < "$out/selinux.txt"); then result selinux PASS "Enforcing"
    else result selinux FAIL "Expected Enforcing; inspect selinux.txt"; fi
else result selinux WARNING "Unable to query SELinux"; fi
if capture vintf 'if command -v checkvintf >/dev/null; then checkvintf --check-compat; else echo "CHECKVINTF_UNAVAILABLE"; exit 127; fi'; then
    if grep -Eiq '(^|[[:space:]])INCOMPATIBLE([[:space:]]|$)' "$out/vintf.txt"; then result vintf FAIL "Checker reported incompatible"
    else result vintf PASS "On-device checker exited zero; not a hardware pass"; fi
elif grep -Eiq '(^|[[:space:]])INCOMPATIBLE([[:space:]]|$)' "$out/vintf.txt"; then result vintf FAIL "Checker reported incompatible"
else result vintf WARNING "Checker unavailable, incomplete, denied or nonzero; inspect vintf.txt"; fi
status_capture apex-list 'com.android.bt(services)?([[:space:]]|@|$)' 'cmd apexservice list --active 2>/dev/null | grep -Ei "com.android.bt|com.android.runtime|com.android.art|com.android.nfc"'
status_capture hal-list 'sysinput|bluetooth.audio|audio.policy|gnss' 'service list | grep -Ei "sysinput|bluetooth.audio|audio.policy|gnss|snap|nfc"'
collect offload 'getprop ro.bluetooth.a2dp_offload.supported; getprop persist.bluetooth.a2dp_offload.disabled'
collect graphics 'dumpsys SurfaceFlinger | grep -Ei "GLES:|Vulkan|RenderEngine|refresh rate|active mode"'
collect memory 'cat /proc/meminfo | grep -E "^(MemTotal|MemAvailable|SwapTotal|SwapFree):"'
collect battery 'dumpsys battery | grep -Ei "level:|temperature:|health:|status:"'
collect thermal 'dumpsys thermalservice'
collect sdhms 'pidof com.sec.android.sdhms; dumpsys activity exit-info com.sec.android.sdhms | head -n 80'
collect camera 'dumpsys media.camera | grep -Ei "camera id|camera device|device version|error|status" | head -n 200'
collect wifi 'cmd wifi status | grep -Ei "Wifi is|frequency|link speed|RSSI|standard|supplicant state"'
collect hotspot 'dumpsys tethering | grep -Ei "TetheringState|TetheredState|LocalOnlyState|error|upstream|available" | head -n 100'
collect radio 'getprop gsm.sim.state; getprop gsm.network.type; getprop gsm.data.network.type'
collect nfc 'dumpsys nfc | grep -Ei "mState=|state:|enabled|discovery enabled" | head -n 80'
collect sensors 'dumpsys sensorservice | grep -Ei "accelerometer|gyroscope|proximity|light sensor|rotation vector" | head -n 80'
collect display 'dumpsys display | grep -Ei "refreshRate|mScreenState|mDisplayState|mActiveModeId" | head -n 80'
collect audio-policy-before 'dumpsys media.audio_policy'
collect audio-flinger-before 'dumpsys media.audio_flinger'
collect bluetooth-before 'dumpsys bluetooth_manager | grep -Ei "A2dp|codec|offload|audio state|connection state|active device"'
collect sysinput-before 'dumpsys input | grep -Ei "Device [0-9]+:|Enabled:|Sources:|KeyboardType:|Motion Ranges:|Touch Input Mapper|DeviceType:"'
since="$(timeout 15 adb shell 'date "+%m-%d %H:%M:%S.000"' | tr -d '\r')"
manual() {
    local key="$1" instruction="$2" answer
    if [[ "$mode" == auto ]]; then result "$key" "NOT TESTED" "Requires tester observation"; return; fi
    printf '\n%s\n' "$instruction"
    while true; do
        if ! read -r -p 'Result [p=pass/f=fail/w=partial/s=skip]: ' answer; then result "$key" "NOT TESTED" "No answer"; return; fi
        case "$answer" in
            p|P) result "$key" PASS "Tester confirmed"; return;;
            f|F) result "$key" FAIL "Tester observed failure"; return;;
            w|W) result "$key" WARNING "Tester observed partial result"; return;;
            s|S|'') result "$key" "NOT TESTED" "Skipped"; return;;
        esac
    done
}
manual a2dp "Play non-private audio through a paired Bluetooth headset. Verify audible output, pause/resume and volume."
collect bluetooth-after-test 'dumpsys bluetooth_manager | grep -Ei "A2dp|codec|offload|audio state|connection state|active device"'
collect audio-policy-after-test 'dumpsys media.audio_policy'
manual speaker_mic "Check speaker audio and record/play a short non-private voice memo using an existing app."
manual touchscreen "Test touch, multi-touch pinch, keyboard, gestures and screen rotation."
manual camera_photo "Take a photo on rear/front cameras; test normal, portrait and macro modes if offered."
manual camera_video "Record/play a short clip on rear/front cameras; test 1080p and advertised 4K modes separately."
manual camera_third_party "Try camera preview and video recording in an already-installed messaging/camera app, without sending anything."
manual wifi_24 "Manually connect to a permitted 2.4 GHz network; verify a page loads."
manual wifi_5 "Manually connect to a permitted 5 GHz network; verify connection and traffic."
manual hotspot "If permitted by your plan, enable hotspot manually and verify a trusted client can connect; check 2.4/5 GHz as offered."
manual mobile_data "If your plan permits, verify mobile data using a small page load and check stability. Do not place calls automatically."
manual calls_sms "Optional: manually test with a consenting contact if your plan permits; otherwise skip. Never call emergency services for testing."
manual nfc "If available, read a harmless NFC tag. Do not test payment or access credentials."
manual gnss "If available, open an existing maps/GNSS app outdoors and verify a fix without sharing location."
manual sensors "Check proximity, rotation and auto-brightness with normal use."
manual fingerprint "Unlock using an already enrolled fingerprint. Do not enroll or remove credentials for the test."
manual aod_lock "Lock/unlock and check AOD if already enabled; verify notifications display normally."
manual gpu_ui "Exercise app switching, scrolling and an existing game briefly. Stop if the phone becomes unusually hot."
manual thermal_behavior "Check normal temperature and stability; do not deliberately overheat or stress the device."
manual general_stability "Check for spontaneous reboot, service crashes or SystemUI freezes during the tests."
collect audio-policy-after 'dumpsys media.audio_policy'
collect audio-flinger-after 'dumpsys media.audio_flinger'
collect sysinput-after 'dumpsys input | grep -Ei "Device [0-9]+:|Enabled:|Sources:|KeyboardType:|Motion Ranges:|Touch Input Mapper|DeviceType:"'
collect thermal-after 'dumpsys thermalservice'
collect battery-after 'dumpsys battery | grep -Ei "level:|temperature:|health:|status:"'
collect sdhms-after 'pidof com.sec.android.sdhms; dumpsys activity exit-info com.sec.android.sdhms | head -n 80'
collect wifi-after 'cmd wifi status | grep -Ei "Wifi is|frequency|link speed|RSSI|standard|supplicant state"'
collect hotspot-after 'dumpsys tethering | grep -Ei "TetheringState|TetheredState|LocalOnlyState|error|upstream|available" | head -n 100'
collect radio-after 'getprop gsm.sim.state; getprop gsm.network.type; getprop gsm.data.network.type'
rc=0
timeout 30 adb logcat -b main -b system -b crash -v threadtime -d -T "$since" 2>"$out/logcat-status.txt" |
    grep -Ei 'A2DP|BluetoothAudio|libbluetooth_jni|libScalable_Encoder|AudioFlinger|AudioPolicyManager|ISehSysInput|SemInputDevice|UNKNOWN_TRANSACTION|BadParcelableException|cannot locate symbol|dlopen failed|CameraService|MediaRecorder|SRIB|SoftAp|hostapd|Tethering|DataNetwork|RILJ|NfcService|SDHMS|ThermalService|SurfaceFlinger|FATAL EXCEPTION|avc: denied' > "$out/compat-live.txt" || rc=$?
printf 'compat-live\t%s\n' "$rc" >> "$out/capture-status.tsv"
if (( rc != 0 )); then result log_review WARNING "Log capture incomplete or no matching lines; inspect status."
elif grep -Eiq 'UNKNOWN_TRANSACTION|BadParcelableException|cannot locate symbol|dlopen failed|FATAL EXCEPTION' "$out/compat-live.txt"; then result log_review WARNING "Potential errors in capture; correlate with observed failures."
else result log_review PASS "No selected severe markers in captured sample; not proof of stability."; fi
# Native Windows Python needs a Windows-compatible absolute path when Bash
# receives /h/... or /c/... from Git for Windows.
python_out="$out"
case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
        command -v cygpath >/dev/null || { echo "cygpath required on Windows" >&2; exit 2; }
        python_out="$(cygpath -am "$out")"
        ;;
esac
python3 - "$python_out" <<'PY'
import collections,csv,json,pathlib,sys
p=pathlib.Path(sys.argv[1])
with (p/'results.tsv').open() as f: rows=list(csv.DictReader(f,delimiter='\t'))
counts=collections.Counter(r['status'] for r in rows)
data={'model':(p/'model.txt').read_text().strip(),'results':rows,'counts':{s:counts[s] for s in ('PASS','FAIL','WARNING','NOT TESTED')},'flash_approved':False,'notes':['PASS is limited to the named observation or diagnostic.','Skipped or inaccessible tests are not evidence of compatibility.','No security, payment or emergency call test.','Raw diagnostics are private until reviewed and redacted.']}
(p/'summary.json').write_text(json.dumps(data,indent=2)+'\n')
text=['# DeathUI E/B runtime validation','',f"Model: {data['model']}",'', '| Test | Status | Evidence |','| --- | --- | --- |']
text += [f"| {r['test']} | {r['status']} | {r['evidence']} |" for r in rows]
text += ['',', '.join(f'{k}: {v}' for k,v in data['counts'].items()),'','Not flash approval. Review raw logs locally before sharing.']
(p/'SUMMARY.md').write_text('\n'.join(text)+'\n')
print(json.dumps(data['counts'],indent=2))
PY
echo "Summary: $out/SUMMARY.md and $out/summary.json"
echo "Share the summary first. Raw logs may contain identifiers, media metadata or private app data; redact before sharing."
