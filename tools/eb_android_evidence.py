"""Narrow, opt-in scan of already readable system diagnostics on BYI1 OrangeFox."""
from eb_boot_check import GUARD
from eb_runtime import adb

# Never send file names, timestamps, property values or raw log lines across ADB.
# Only framework records are eligible. Skip apps, unrelated reports and tombstones.
TAGS = ("system_server_crash", "system_server_watchdog", "system_server_native_crash")
CRASH_RULES = {
    "fatal_java": "fatal exception in system process|system_server crash",
    "native_fault": "fatal signal|abort message:|sig(abrt|segv|bus)",
    "watchdog": "blocked in (handler|monitor)|watchdog killing",
    "system_service_start": "failed to (start|boot|create) service|failed to start boot phase",
    "nested_cause": "caused by:",
    "null_pointer": "nullpointerexception",
    "illegal_state": "illegalstateexception",
    "security_exception": "securityexception",
    "class_loading": "classnotfoundexception|noclassdeffounderror|nosuchmethoderror|verifyerror",
    "native_loading": "unsatisfiedlinkerror|dlopen failed|cannot locate symbol",
    "linkage": "incompatibleclasschangeerror|abstractmethoderror",
    "binder": "deadobjectexception|unknown.transaction|badparcelableexception",
    "missing_package": "namenotfoundexception|packagemanagerexception|packageparserexception",
    "resource_failure": "resources.*notfoundexception|inflateexception",
    "file_failure": "filenotfoundexception|ioexception|sqlite.*exception",
    "policy_permissions": "permission denial|privileged permissions not in privapp",
    "storage_context": "storage(manager|session)|userdatapreparer|voldexception|fscrypt|mountservice",
    "package_context": "packagemanagerservice|installd|permissionmanagerservice",
    "key_context": "keystoreexception|keymint|locksettingsservice|gatekeeper",
    "graphics_context": "displaymanagerservice|surfaceflinger|surfacecontrol|graphics[.]composer",
    "audio_context": "audioservice|audiopolicy|audioflinger",
    "biometric_context": "biometricservice|fingerprintservice",
    "connection_context": "connectivityservice|wifiservice|bluetoothmanagerservice",
    "vendor_context": "vendor[.]samsung[.]hardware|vendor[.]samsung_slsi",
    "vintf_context": "vintf|servicenotfoundexception",
}
RESCUE_RULES = {
    "rescue_event": "rescueparty|rescue party|rescue level",
    "repeated_boot": "boot loop|bootloop|infinite reset|repeated boot",
    "package_watchdog": "packagewatchdog|package watchdog",
    "system_server": "system_server|system server",
    "package_parse": "failed to parse|packageparserexception",
    "permission": "permission denial|privileged permissions not in privapp",
    "settings": "failed to read.*settings|settingsprovider",
}


def command(tag):
    if tag not in (*TAGS, "rescue_history"):
        raise ValueError("Unrecognized diagnostic source")
    history = tag == "rescue_history"
    rules = RESCUE_RULES if history else CRASH_RULES
    query = ("set -- /data/system/uiderrors.txt; " if history else
             f"set -- /data/system/dropbox/{tag}@[0-9]*.txt*; ")
    filters = " ".join("-e '/" + exp + "/{h;s/.*/" + key + "/p;g;}'" for key, exp in rules.items())
    # Lexical order of equal-width Android millisecond filenames gives the
    # latest five retained entries for this tag. Their boot identity is unknown.
    return (GUARD + "set -o pipefail; " + query +
            'while [ "$#" -gt 5 ]; do shift; done; '
            'for f in "$@"; do [ -f "$f" ] && [ ! -L "$f" ] && [ -r "$f" ] || continue; '
            'case "$f" in *.txt|*.txt.gz) ;; *) continue;; esac; echo begin; '
            '{ case "$f" in *.txt.gz) gzip -dc "$f";; *) cat "$f";; esac && echo; } | '
            "LC_ALL=C tr 'A-Z' 'a-z' | LC_ALL=C sed -n -E " + filters +
            " || exit 52; echo end; done; exit 0")


def parse(tag, rc, raw):
    permitted = RESCUE_RULES if tag == "rescue_history" else CRASH_RULES
    reports, active = [], None
    for token in raw.decode("ascii", "replace").splitlines():
        if token == "begin" and active is None and len(reports) < 5:
            active = []
        elif active is not None and token == "end":
            reports.append(active)
            active = None
        elif active is not None and token in permitted:
            if token not in active:
                active.append(token)
        else:
            return {"status": "unexpected_output"}
    if rc or active is not None:
        return {"status": "incomplete", "exit_code": rc, "complete_records": reports}
    if not reports:
        return {"status": "absent_or_unreadable"}
    return {"status": "markers_only" if any(reports) else "no_markers", "records": reports}


def inspect():
    rc, state = adb("get-state")
    if rc or state.strip() not in (b"device", b"recovery"):
        return {"status": "no_single_device"}
    rc, ready = adb("shell", GUARD + "echo ready")
    if rc or ready.strip() != b"ready":
        return {"status": "recovery_unconfirmed"}
    sources = {}
    for tag in (*TAGS, "rescue_history"):
        rc, raw = adb("shell", command(tag), timeout=35)
        sources[tag] = parse(tag, rc, raw)
        if rc in (41, 124, 126, 127):
            break
    return {"status": "unattributed_records", "sources": sources}
