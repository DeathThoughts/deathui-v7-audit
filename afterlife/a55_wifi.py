#!/usr/bin/env python3
"""The A55's Wi-Fi settings, in a small settings package of our own.

Android's Wi-Fi module brings default settings, and every phone changes some of them with packages that hold nothing but
values. Samsung has five such packages for the A55. One UI 7 keeps them in the system partition, One UI 9 in the product
partition. DeathUI 9 has the system partition of One UI 9 and the product partition of One UI 7, so it has none of the five,
and Wi-Fi ran with the defaults: nobody looked for known networks while the screen was off, every network saw the phone's
real address, and Samsung's own Wi-Fi service asked a helper that was not in use, once a second.

This makes one package with the values below. It has no file of Samsung's in it. Its frame is a package that the port
already has (MODEL), whose only value goes and whose signing block stays: for a package in the system partition Android
reads the certificate and does not compare the contents, as with SecSettings.apk.
"""
import io
import os
import struct
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apk  # noqa: E402
import arsc  # noqa: E402

FOLDER = "/system/system_ext/overlay"
PATH = FOLDER + "/DeathUIWifiA55.apk"
MODEL = FOLDER + "/DeathUIWifiBandA55/DeathUIWifiBandA55.apk"
NAME = "com.deathui.a55.wifi.resources"
MODEL_NAME, MODEL_VERSION = "com.deathui.a55.wifi.band.resources", "1.0-byi4-5ghz-band-test"

# One UI 7 for the A55 (BYI1) has these values, and so has One UI 9 for the A55 (EZJ1). There are three exceptions. The settings
# marked with (9) came after One UI 7. EZJ1 repeats the search with the screen off more often (PnoScanIterations and
# PnoScanIntervalMultiplier), where One UI 7 has Android's defaults. And EZJ1 has four times bigger buffers. In these two cases
# One UI 7 counts, because the firmware of the Wi-Fi chip is from there. Settings of the A55 that are the same as the defaults
# are not here.
VALUES = {
    # Samsung's own Wi-Fi service reads the signal and the counters through the helper wificond. That one only knows the
    # interface when the Wi-Fi module uses it as well. The helper is the same file as in EZJ1. (9)
    "bool/config_wificondMigrationEnabled": False,
    # Looking for known networks, also with the screen off, where the chip does it alone.
    "bool/config_wifi_background_scan_support": True,
    "integer/config_wifiMovingPnoScanIntervalMillis": 160000,
    "integer/config_wifiStationaryPnoScanIntervalMillis": 160000,
    "integer/config_wifiPnoScanLowRssiNetworkRetryStartDelaySec": 160,
    "integer/config_wifiPnoScanLowRssiNetworkRetryMaxDelaySec": 160,
    "array/config_wifiConnectedScanIntervalScheduleSec": [10, 20, 40, 80, 160],
    "array/config_wifiDisconnectedScanIntervalScheduleSec": [10, 20, 40, 80, 160],
    "array/config_wifiDisconnectedScanType": [2, 2, 2, 2, 1],
    # Which network is the best one, and when to leave it.
    "bool/config_wifi_fast_bss_transition_enabled": True,
    "bool/config_wifi_framework_enable_associated_network_selection": False,
    "bool/config_wifiHighMovementNetworkSelectionOptimizationEnabled": False,
    "integer/config_wifiFrameworkLastSelectionMinutes": 240,
    "integer/config_wifiFrameworkSecureNetworkBonus": 540,
    "integer/config_wifi_framework_wifi_score_entry_rssi_threshold_24GHz": -78,
    "integer/config_wifi_framework_wifi_score_entry_rssi_threshold_5GHz": -75,
    "integer/config_wifiFrameworkScoreEntryRssiThreshold6ghz": -81,
    "integer/config_wifiFrameworkScoreBadRssiThreshold6ghz": -84,
    "integer/config_wifiChannelUtilizationOverride2g": 102,  # (9)
    "integer/config_wifiChannelUtilizationOverride5g": 38,  # (9)
    "integer/config_wifiChannelUtilizationOverride6g": 7,  # (9)
    "integer/config_wifiNetworkNotFoundEventThreshold": 5,
    "array/config_wifiRssiLevelThresholds": [-88, -82, -74, -63],
    # Speed and power.
    "string/config_wifi_tcp_buffers": "524288,1048576,4194304,524288,1048576,4194304",
    "bool/config_wifi5ghzSupport": True,
    "bool/config_wifi11axSupportOverride": True,
    "bool/config_wifiTwtSupported": False,
    "bool/config_wifiLowLatencyLockDisableChipPowerSave": False,
    "bool/config_wifiApplicationCentricQosPolicyFeatureEnabled": False,
    # Security. A random address for each network, except for some of Korean carriers.
    "bool/config_wifi_connected_mac_randomization_supported": True,
    "array/config_wifiForceDisableMacRandomizationSsidList": ['"KT WiFi "', '"KT GiGA WiFi "', '"T wifi zone"'],
    "array/config_wifiForceDisableMacRandomizationSsidPrefixList": ['"U+Net"', '"KT_GiGA_5G_IPTV_"'],
    "bool/config_wifiSaeH2eSupported": True,
    "bool/config_wifiSaeUpgradeOffloadEnabled": True,
    "bool/config_wifiAllowInsecureEnterpriseConfigurationsForSettingsAndSUW": True,
    # Saved networks and names.
    "integer/config_wifiMaxNumWifiConfigurations": 200,
    "bool/config_wifiAlwaysPreferSharedMechanism": True,  # (9)
    "array/config_wifiCharsetsForSsidTranslation": [
        "all,EUC-KR", "zh,GBK", "zh-CN,GBK", "zh-HK,GBK", "zh-MO,GBK", "zh-SG,GBK", "zh-TW,GBK"],
    # Networks of a carrier or a provider.
    "integer/config_wifiImsiProtectionNotificationDelaySeconds": 900,
    "bool/config_wifiPasspointUseApWanLinkStatusAnqpElement": False,
    "bool/config_wifiFlushAnqpCacheOnWifiToggleOffEvent": False,
    # Wi-Fi Direct and Wi-Fi Aware, for Quick Share, Smart View and the like.
    "bool/config_p2pInvitationReceivedDialogShowRemainingTime": False,
    "integer/config_p2pInvitationReceivedDialogTimeoutMs": 30000,
    "bool/config_p2pWaitForPeerInviteOnInviteStatusInfoUnavailable": True,
    "integer/config_wifiP2pJoinRequestAuthorizingTimeoutMs": 3000,
    "bool/config_wifiAllowMultipleNetworksOnSameAwareNdi": True,
    "bool/config_wifiAwareNdpSecurityUpdateOnSameNdi": True,
    "bool/config_wifiUserApprovalNotRequireForDisconnectedP2p": True,
    "bool/config_wifiUserApprovalRequiredForD2dInterfacePriority": True,
    "integer/config_wifiUserApprovalForD2dTimeoutSeconds": 30,  # (9)
    "bool/config_wifiDialogCanceledOnTouchOutside": True,
    "bool/config_wifiWaitForDestroyedListeners": True,
    "array/config_wifiP2pAwareConcurrencyAllowlist": ["com.samsung.android.mdx.kit", "com.sec.android.nan"],
    # Apps that may look for networks or measure distances as often as they want, and the managers of company phones.
    "array/config_wifiBackgroundScanThrottleExceptionList": [
        "com.lguplus.lgugpsnwps", "com.skt.hps20client", "com.samsung.android.ipsgeofence",
        "com.samsung.android.samsungpositioning", "com.samsung.android.networkdiagnostic", "com.samsung.android.rubin.app",
        "com.samsung.android.knox.dai", "com.samsung.android.knox.rtls", "com.baidu.map.location", "com.amap.android.location",
        "com.tencent.android.location", "com.sec.clocationservice", "com.samsung.android.ce", "com.samsung.android.mcfds"],
    "array/config_wifiForegroundScanThrottleExceptionList": [
        "com.samsung.android.ipsgeofence", "com.samsung.android.samsungpositioning", "com.samsung.android.knox.dai",
        "com.samsung.android.knox.rtls", "com.baidu.BaiduMap", "com.autonavi.minimap", "com.samsung.android.ce",
        "com.samsung.android.mcfds"],
    "array/config_wifiBackgroundRttThrottleExceptionList": ["com.samsung.android.mcfds", "com.samsung.android.ce"],
    "array/config_oemPrivilegedWifiAdminPackages": [
        "com.sec.knox.kccagent", "com.sec.enterprise.knox.cloudmdm.smdms", "com.samsung.android.knox.kpu",
        "com.samsung.android.knox.kpu.beta", "com.samsung.android.knox.kpu.poc", "com.samsung.android.knox.kpu.demo"],
    # The log, and a help page that is for Pixel phones only.
    "integer/config_wifiConnectivityLocalLogMaxLinesHighRam": 1024,
    "bool/config_aware_vdbg_enable_on_verbose_logging": True,
    "string/config_wifiApmEnhancementHelpLink": "",
}


def pool(texts):
    """A string pool in UTF-8."""
    def size(n):
        return bytes([n]) if n < 0x80 else bytes([n >> 8 | 0x80, n & 0xff])
    offsets, data = [], b""
    for text in texts:
        raw = text.encode("utf-8")
        offsets.append(len(data))
        data += size(len(text.encode("utf-16-le")) // 2) + size(len(raw)) + raw + b"\0"
    data += bytes(-len(data) % 4)
    start = 28 + 4 * len(texts)
    return struct.pack(f"<HHIIIIII{len(texts)}I", 1, 28, start + len(data), len(texts), 0, 0x100, start, 0, *offsets) + data


def table(package, values):
    """A resource table in which every name has one value, for all languages, sizes and themes."""
    names = sorted(values)
    kinds = sorted({name.split("/")[0] for name in names})
    texts, chunks = {}, b""

    def item(value):
        if isinstance(value, bool):
            kind, value = 0x12, -value
        elif isinstance(value, int):
            kind = 0x10
        else:
            kind, value = 3, texts.setdefault(value, len(texts))
        return struct.pack("<HxBi", 8, kind, value)

    for number, kind in enumerate(kinds, 1):
        offsets, entries = [], b""
        for key, name in enumerate(names):
            if name.split("/")[0] != kind:
                continue
            offsets.append(len(entries))
            value = values[name]
            if isinstance(value, list):
                entries += struct.pack("<HHIII", 16, 1, key, 0, len(value))
                entries += b"".join(struct.pack("<I", 0x01000001 + i) + item(v) for i, v in enumerate(value))
            else:
                entries += struct.pack("<HHI", 8, 0, key) + item(value)
        n = len(offsets)
        start = 84 + 4 * n
        chunks += struct.pack(f"<HHIBxxxI{n}I", 0x202, 16, 16 + 4 * n, number, n, *[0] * n)
        chunks += struct.pack(f"<HHIBxxxIII60x{n}I", 0x201, 84, start + len(entries), number, n, start, 64, *offsets) + entries
    types, keys, head = pool(kinds), pool([name.split("/")[1] for name in names]), 288
    body = pool(list(texts)) + struct.pack(
        "<HHII256sIIIII", 0x200, head, head + len(types) + len(keys) + len(chunks), 0x7f, package.encode("utf-16-le"),
        head, 0, head + len(types), 0, 0) + types + keys + chunks
    return struct.pack("<HHII", 2, 12, 12 + len(body), 1) + body


def manifest(data):
    """The model's manifest with the name and the version of the new package."""
    texts, end = arsc.strings(data, 8)
    if texts.count(MODEL_NAME) != 1 or texts.count(MODEL_VERSION) != 1:
        raise ValueError(f"{MODEL} is not the package that this was written for")
    body = pool([{MODEL_NAME: NAME, MODEL_VERSION: "1.0"}.get(text, text) for text in texts]) + data[end:]
    return struct.pack("<HHI", 3, 8, 8 + len(body)) + body


def build(model):
    """The new package, out of the bytes of the model."""
    with zipfile.ZipFile(io.BytesIO(model)) as z:
        new = {"AndroidManifest.xml": manifest(z.read("AndroidManifest.xml")), "resources.arsc": table(NAME, VALUES)}
    with tempfile.TemporaryDirectory() as folder:
        source, out = os.path.join(folder, "model.apk"), os.path.join(folder, "new.apk")
        with open(source, "wb") as f:
            f.write(model)
        apk.repack(source, out, new)
        with open(out, "rb") as f:
            return f.read()
