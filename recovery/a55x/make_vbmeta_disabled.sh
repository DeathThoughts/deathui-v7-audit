#!/usr/bin/env bash
# Build the verification-disabled vbmeta the A55x test phones already use with OrangeFox R12.0_8,
# so a tester no longer makes it by hand. The same file serves the SM-A556B and the SM-A556E:
# it carries no key and no descriptor, only flags 2 (AVB_VBMETA_IMAGE_FLAGS_VERIFICATION_DISABLED).
set -euo pipefail

output=${1:?usage: make_vbmeta_disabled.sh OUTPUT_DIR}
# external/avb at the android-16.0.0_r1 tag, and the avbtool.py it holds.
commit=5ac0c3a071d811846a62412383dd6e259f341e6e
tool_sha256=e5a664a38db623da00f080219bc0ee60a640a9dc4a872803616fae4938ac749b
# The vbmeta.img the testers made by hand with that avbtool on 20 December 2026.
image_sha256=fe1f4b55088fbc97040bc898d8b076f93c93e203c8ba7a15c8348080351f4ca2

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL --retry 3 "https://android.googlesource.com/platform/external/avb/+/$commit/avbtool.py?format=TEXT" |
    base64 -d > "$work/avbtool.py"
printf '%s  %s\n' "$tool_sha256" "$work/avbtool.py" | sha256sum -c -
mkdir -p "$output"
python3 -I "$work/avbtool.py" make_vbmeta_image --flags 2 --padding_size 4096 --output "$output/vbmeta.img"

python3 -I - "$output/vbmeta.img" <<'PYTHON'
import struct
import sys

data = open(sys.argv[1], "rb").read()
auth, aux, algorithm = struct.unpack_from(">QQI", data, 12)
flags, = struct.unpack_from(">I", data, 120)
checks = {
    "size is 4096 bytes": len(data) == 4096,
    "magic is AVB0": data[:4] == b"AVB0",
    "no signature or key (algorithm NONE, empty blocks)": (algorithm, auth, aux) == (0, 0, 0),
    "flags are 2 (verification disabled)": flags == 2,
    "nothing follows the 256-byte header": not any(data[256:]),
}
for name, passed in checks.items():
    print(("ok   " if passed else "FAIL ") + name)
if not all(checks.values()):
    sys.exit(1)
PYTHON
printf '%s  %s\n' "$image_sha256" "$output/vbmeta.img" | sha256sum -c -

# Odin flashes a tar whose member is named after the partition.
(cd "$output" &&
    tar -H ustar --owner=0 --group=0 --numeric-owner --mode=0644 --mtime=@0 -cf vbmeta.tar vbmeta.img &&
    sha256sum vbmeta.img vbmeta.tar > SHA256SUMS)
printf '%s\n' \
    'Verification-disabled vbmeta (flags 2) for unlocked SM-A556B and SM-A556E test phones.' \
    "Made with AOSP avbtool 1.3.0 from external/avb $commit (android-16.0.0_r1):" \
    '  avbtool.py make_vbmeta_image --flags 2 --padding_size 4096 --output vbmeta.img' \
    'It turns off AVB verification on the whole phone: the bootloader no longer checks boot, vendor_boot,' \
    'the dynamic partitions or any other image, so a damaged or altered image is not reported.' \
    'Flash it only on a test phone with an unlocked bootloader: vbmeta.tar in the AP slot of Odin,' \
    'or vbmeta.img with fastboot from OrangeFox'"'"'s fastbootd (Samsung phones have no bootloader fastboot).' \
    'To undo it, flash the stock vbmeta.img from the AP of that phone'"'"'s own firmware.' \
    > "$output/README.txt"
