#!/usr/bin/env bash
# Fetch what the virtual phone needs into a directory. Files that are there already stay.
#   fetch.sh DIRECTORY [SM-A556B|SM-A556E]
# The images need 16 GB while they unpack and 8 GB in the end. gh needs a token that can read the Actions artifacts of
# this repository and the releases with the stock files, which are in a private one.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
model=${2:-SM-A556B}
stock=DeathThoughts/deathui-a55-integration
kernel=https://github.com/DeathThoughts/Deaths-Kernel/releases/download/v2.0/Deaths-Kernel-V2.0-A55x-6.1.196-KSUNext.zip
kernel_sha256=3cf9fb1b5ac62f84cde2942ab981bd00e1e90055e52b8d15d1a58eb4a9005150
mkdir -p "$1"
cd "$1"
trap 'rm -rf inputs download.zip' EXIT

pin() { jq -er --arg model "$model" "$2" "$root/$1"; }

# take NAME PIN: give the file with this SHA-256 its name
take() { mv "inputs/$2" "$1"; }

if [ ! -e system.img ] || [ ! -e vendor.img ]; then
    "$root/pack/fetch.sh" inputs images
    take system.img "$(pin pack/pack.json .corrected_system.sha256)"
    take vendor.img "$(pin references/eb-beta1.json '.profiles[$model].vendor.sha256')"
fi

if [ ! -e orangefox.img ] || [ ! -e twrp.img ]; then
    "$root/pack/fetch.sh" inputs recoveries
    for name in OrangeFox TWRP; do
        take "${name,,}.img" "$(pin pack/pack.json \
            ".odin[\"Odin Flashable Files/$name with Disabled VBMeta.tar\"][\"vendor_boot.img\"]")"
    done
fi

if [ ! -e stock ]; then
    asset=$(gh api "repos/$stock/releases/tags/$(pin kernel/pins.json '.stock_releases[$model]')" --jq '.assets[0].id')
    gh api -H 'Accept: application/octet-stream' "repos/$stock/releases/assets/$asset" > download.zip
    sha256sum -c <<< "$(pin references/eb-beta1.json '.profiles[$model].stock_archive_sha256')  download.zip"
    unzip -q download.zip boot.img init_boot.img odm_a.img system_dlkm_a.img vendor_dlkm_a.img -d stock
fi

if [ ! -e Image ]; then
    curl -fsSL --retry 3 -o download.zip "$kernel"
    sha256sum -c <<< "$kernel_sha256  download.zip"
    unzip -q download.zip Image
fi
# For start_image.py. Older builds disappear from the server, so this takes the newest one.
if [ ! -e lineage-init_boot.img ]; then
    curl -fsSL --retry 3 https://download.lineageos.org/api/v2/devices/a55x/builds |
        jq -er '.[0].files[] | select(.filename == "init_boot.img") | "\(.url) \(.sha256)"' > lineage
    read -r url sha256 < lineage
    curl -fsSL --retry 3 -o lineage-init_boot.img "$url"
    sha256sum -c <<< "$sha256  lineage-init_boot.img"
fi
rm -f download.zip lineage
ls -l
