# DeathUI 9 A55 tester handover

Compare stock One UI 9 on the SM-A556E with DeathUI 9 on stock A556E BYI4 vendor and ODM. See [BYI4_FOLLOWUP.md](BYI4_FOLLOWUP.md) and [BYI4_COMPATIBILITY.md](BYI4_COMPATIBILITY.md) for the source audit.

- Tester build commit: `72ddead6a1a363f44558ddf30daab7d9d143b567`.
- [Actions run 47480108643 and tester ZIP](https://github.com/DeathThoughts/deathui-v7-audit/actions/runs/47480108643/artifacts/15915634266).
- `system.img` SHA-256: `5c69ec45fb2cc8df543303f7f39c4a1ea792d9a99aa2f065dc14e9ba510bdc49`.

Offline checks verified the stock A55 camera XML with macro ID 60 and two V7-style UHD60 profiles, the stock CNN, HumanAware and OpenCV test set, the SDHMS policy adaptation, VNDK 34/VINTF and branding. Hardware validation is pending. The ZIP contains `SoftapOverlay-wificond-test.apk` separately for an authorized product-overlay test. Its test certificate is for the fixture. The system image does not activate it.

Stock One UI 9 reported 5 GHz SoftAP channels 149, 153, 157, 161 and 165, driver country `VN`, and capability mask `109`. No SoftAP manager was active. The earlier DeathUI capture had Wi-Fi off when queried, prior driver country `PH`, and mask `45`. Match the country, Wi-Fi state and sharing mode before drawing a backend conclusion. Preserve stock 6 GHz behavior and regulatory checks.

Open work includes camera runtime compatibility, saved hotspot bands and traffic, Bluetooth routing, spontaneous RIL resets, Knox Guard and ISehSem compatibility, NFC and Cast patch signing, GPU warnings, SystemUI jank, AOD, and emergency-alert reception. Keep SELinux Enforcing and use the ROM's trusted signing process for APEX integration.

## Capture setup

Run in Termux outside Debian with root after a normal reboot. Use `rom=deathui9` on the tester image. On unrooted stock, reproduce the issues and use Developer options → Take bug report. Every `logcat` command here dumps the existing buffers and exits.

```sh
termux-setup-storage
su -c id
rom=stock-ui9
out="/sdcard/Download/a55-$rom-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$out"
snap() {
  name=$1
  shift
  su -c "date; $*" > "$out/$name.txt" 2>&1
}
snap build 'getprop ro.build.fingerprint; getprop ro.vendor.build.fingerprint; getprop gsm.version.baseband; uname -a; getenforce; uptime'
snap boot-logs 'logcat -b main -b system -b radio -b crash -b events -d -v threadtime'
```

## Targeted commands for gaps in the first ZIP

Capture Wi-Fi with Wi-Fi enabled and a 5 GHz network connected. Capture hotspot again during the actual attempt. Use distinct filenames for Wi-Fi sharing on and off. For the product overlay experiment, collect the same lookup before and after applying it.

```sh
snap wifi 'getprop init.svc.wificond; cmd wifi status; cmd wifi get-country-code; cmd wifi get-nl80211-channels-mhz 5; cmd wifi get-allowed-channel -b 6; dumpsys wifi'
snap hotspot 'dumpsys wifi; dumpsys tethering; dumpsys connectivity'
snap wifi-overlay-before 'getprop init.svc.wificond; cmd overlay list --user 0; cmd overlay lookup --user 0 com.android.wifi.resources com.android.wifi.resources:bool/config_wificondMigrationEnabled; cmd overlay lookup --user 0 com.android.wifi.resources com.android.wifi.resources:string/config_wifiSoftap5gChannelList'
```

Capture Bluetooth while a re-paired headset plays a local file. Capture cellular immediately after a spontaneous drop with Wi-Fi off. Run the camera snapshot after testing macro, 50 MP, rear and front UHD60, Portrait and AI Eraser.

```sh
snap bluetooth 'dumpsys bluetooth_manager; dumpsys media.audio_policy; dumpsys media.audio_flinger'
snap cellular 'getprop gsm.version.baseband; getprop ril.rildreset; dumpsys telephony.registry; dumpsys connectivity; logcat -b radio -b crash -d -v threadtime'
snap camera 'dumpsys media.camera; dumpsys activity exit-info com.sec.android.app.camera; dumpsys activity exit-info com.sec.android.mimage.photoretouching; logcat -b crash -d -v threadtime'
snap health-and-thermal 'pidof com.sec.android.sdhms; dumpsys activity exit-info com.sec.android.sdhms; dumpsys thermalservice; dumpsys activity exit-info com.sec.android.app.shealth'
snap nfc-and-ui 'dumpsys nfc; dumpsys display; settings --user current get secure sysui_qs_tiles; dumpsys apexservice'
```

Capture services after a normal boot. Open and close Quick Settings several times before capturing SystemUI. Collect framework events after the picker or AutoLock failure, or after boot for receiver initialization.

```sh
snap service-compat 'getenforce; ps -AZ; service list; lshal; logcat -b main -b system -b radio -b crash -d -v threadtime | grep -Ei "ISehSem|kgclient|ISehKg|tlc\.kg|kg30|ISehRadioBridge|avc: denied"'
snap systemui-and-gpu 'dumpsys gfxinfo com.android.systemui; dmesg | grep -Ei "sgpu|drm_WARN_ON|poll_enabled" | tail -n 100'
snap framework-events 'logcat -b main -b system -b radio -b crash -d -v threadtime | grep -Ei "CellBroadcast|GSM_BROADCAST|NsdPicker|_googlecast|AutoLockSafetyCenterIntentOperation"'
snap end-logs 'logcat -b main -b system -b radio -b crash -b events -d -v threadtime'
tar -czf "$out.tar.gz" -C "$(dirname "$out")" "$(basename "$out")"
echo "$out.tar.gz"
```

Use an original UHD60 recording to check resolution and frame timing. A hotspot pass requires a client to join and pass traffic. An NFC pass requires a successful tag read. CellBroadcast logs verify initialization, and reception needs a supported carrier or authorized test alert. Review archives for private identifiers before sharing.
