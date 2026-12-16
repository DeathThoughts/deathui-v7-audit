"""Short, read-only low-light protocol for an already installed DeathUI 9 candidate."""
import argparse
import datetime
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import eb_release as eb
import eb_runtime as runtime

TRIALS = {
    "daylight": "In good light, take one rear 1x Auto photo. Reopen the saved photo.",
    "low_light": "Dim the same scene. Use rear 1x Auto without flash. Reopen the saved photo.",
    "night": "Keep the same scene. Use rear 1x Night, wait for processing and reopen the photo.",
    "night_reopen": "Exit and reopen Camera normally. Repeat the same Night shot and check the save.",
}
ANSWERS = {
    "p": ("PASS", "Photo saved and reopened"),
    "o": ("FAIL", "Could not open Camera"),
    "c": ("FAIL", "Crash or failure at capture"),
    "r": ("FAIL", "Failure while processing"),
    "s": ("FAIL", "No usable saved photo"),
    "u": ("FAIL", "Failure at unknown stage"),
    "w": ("WARNING", "Partial or uncertain result"),
    "": ("NOT TESTED", "Skipped"),
}
# Only fixed class names cross the ADB boundary. Match both terms on ONE source line.
LOADER = "(dlopen failed|cannot locate symbol|fail to load library|could not load library|library .*not found)"
RULES = {
    "aiq_load_error": (LOADER, "libAIQSolution_MPI"),
    "localtm_load_error": (LOADER, "libLocalTM_pcc"),
    "multiframe_load_error": (LOADER, "libMultiFrameProcessing30"),
    "swisp_load_error": (LOADER, "libSwIsp"),
    "snap_load_error": (LOADER, "(libsnap_aidl|CreateSnapSession|DestroySnapSession)"),
    "node_2710200_error": ("2710200", "(fail|InvalidOperationException|[Ee]rror)"),
    "snap_open_error": ("snap open failed",),
    "snap_transaction_error": ("(ISehSnap|libsnap_aidl)", "(UNKNOWN_TRANSACTION|BadParcelableException)"),
    "tuning_read_error": ("(pcc_.*[.]json|pcc_tunefile_map[.]txt)", "([Ff]ail|not found|[Ee]rror|denied)"),
    "localtm_fallback": ("(use global tone map file|failed to read (Pcc|global) tuning data file)",),
    "localtm_default_read_error": ("pcctune[.]dat", "([Ff]ail|not found|[Ee]rror|denied)"),
    "localtm_invalid": ("tune file is invalid",),
    "pcc_load_error": ("Dynamic loading of PCC Failed",),
    "object_detector_load_error": (LOADER, "libObjectDetector_v1"),
    "night_composer_seen": ("SuperNightNodeChainComposer",),
    "camera_service_seen": ("CameraService",),
    "postprocess_exception_seen": ("PostProcessThread", "(FATAL EXCEPTION|[Ee]xception)"),
}
ERRORS = set(RULES) - {"night_composer_seen", "camera_service_seen"}


def filters():
    rules = []
    for label, patterns in RULES.items():
        fragment = "h; s/.*/" + label + "/p; g"
        for pattern in reversed(patterns):
            fragment = "/" + pattern + "/{ " + fragment + "; }"
        rules.append("-e '" + fragment + "'")
    return "sed -n -E " + " ".join(rules)


def load_reference():
    if not hasattr(globals().get("__loader__"), "archive"):
        return eb.load()
    with ZipFile(__loader__.archive) as kit:
        data = kit.read("eb-beta1.json").replace(b"\r\n", b"\n")
    eb.require(eb.digest(data) == eb.LOCK_SHA256, "Invalid kit reference")
    manifest = eb.decode(data)
    eb.validate(manifest)
    return manifest


def identity(manifest, directory, model, manual):
    pins = [manifest["system"], manifest["profiles"][model]["vendor"]]
    hashes = []
    for pin in pins:
        if manual:
            value = input("Verified SHA-256 from the original " + pin["file"] + " record > ").strip().lower()
            eb.require(value == pin["sha256"], "Wrong or missing image record")
        else:
            print("Checking", pin["file"], flush=True)
            eb.check_file(directory / pin["file"], pin, erofs=True)
        hashes.append(pin["sha256"])
    return hashes


class NightSession(runtime.Session):
    manual = TRIALS

    def window(self, name, started):
        rc, stamp = started
        if rc or not re.fullmatch(rb"[0-9]{10}\.[0-9]{1,9}", stamp.strip()):
            self.result(name + "_signals", "WARNING", "No usable device clock. No log fallback.")
            return
        start = stamp.strip().decode("ascii")
        cmd = ("set -o pipefail; logcat -b main -b system -b crash -d -T " + start +
               " | " + filters() + " | tail -n 2001")
        rc, labels, incomplete = self.capture(name + "_signals", cmd, "|".join(RULES))
        warning = incomplete or not ERRORS.isdisjoint(labels)
        observed = ", ".join(sorted(set(labels))) or "No matching signals"
        if incomplete:
            observed += " (incomplete)"
        self.result(name + "_signals", "WARNING" if warning else "PASS",
                    f"{observed} (exit {rc}, capture only)")

    def collect(self):
        if not self.preflight():
            return False
        self.check_assets("localtm_map", eb.LOCALTM_FILES)
        self.check_assets("swisp_models", eb.SWISP_MODELS)
        changed = [row["test"] for row in self.results if row["status"] != "PASS"]
        self.meta["live_file_checks"] = "incomplete or changed" if changed else "selected checks match"
        if changed:
            print("Live checks need review. Keep these observations separate from frozen evidence.")
        print("Use one non-private subject. Never share photos. Start each attempt only when prompted.")
        for key, prompt in TRIALS.items():
            started = runtime.adb("shell", "date +%s.%N")
            print("\n" + prompt)
            while True:
                try:
                    answer = input("p saved / o open error / c capture crash / r processing error / "
                                   "s save error / u other failure / w uncertain / Enter skip > ").strip().lower()
                except EOFError:
                    answer = ""
                if answer in ANSWERS:
                    break
            status, stage = ANSWERS[answer]
            self.result(key, status, stage, "manual")
            if status != "NOT TESTED":
                self.window(key, started)
        if any(r["status"] == "NOT TESTED" for r in self.results):
            self.result("coverage", "WARNING", "One or more attempts skipped")
        return self.exact("end_device", None, "device", "device", fatal=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, default=Path.cwd(), help="Original unmodified extracted image directory")
    parser.add_argument("--records", action="store_true", help="Use exact previously recorded image SHA-256 values")
    parser.add_argument("--tester", help="Short alias")
    parser.add_argument("--region", help="Physical CSC or region")
    parser.add_argument("--model", choices=eb.MODELS, help="Independently confirmed physical model")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        manifest = load_reference()
        if not sys.stdin.isatty():
            parser.error("Use an interactive terminal")
        print("Read-only camera check. Use an existing authorized ADB connection. No installation.")
        print("Use the original image pair or --records for SHA-256 values computed earlier.")
        model = args.model or input("Physical model (SM-A556E or SM-A556B) > ").strip().upper()
        eb.require(model in eb.MODELS, "Unexpected model")
        region = args.region or input("Actual CSC or region code (no serial number) > ").strip().upper()
        tester = args.tester or input("Short tester alias > ").strip()
        eb.require(re.fullmatch("[A-Z][A-Z0-9]{1,4}", region) and
                   re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,19}", tester), "Invalid region or tester alias")
        system, vendor = identity(manifest, args.images, model, args.records)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        out = Path("Night-" + model + "-" + stamp)
        data = argparse.Namespace(out=out, model=model, region=region, tester=tester,
                                  mode="guided", phase="functional", baseline=False,
                                  firmware=eb.MODELS[model], system_sha256=system, vendor_sha256=vendor)
        session = NightSession(data, manifest)
        session.meta.update(protocol="night-v1", provenance=("tester records" if args.records else "verified host images")
                            + ", installed partition hashes not read")
        code = session.finish(session.collect())
        print("Review", out / "SUMMARY.md", "and the filtered evidence before sharing.")
        return code
    except ValueError as exc:
        print("Stopped.", exc, file=sys.stderr)
        return 2
    except (OSError, EOFError, KeyError) as exc:
        print("Stopped. Check the physical model, CSC, alias, original image files and output directory.",
              type(exc).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
