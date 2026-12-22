#!/usr/bin/env bash
# Offline comparison of the A55x recovery CI builds with stock B and E and with the published
# OrangeFox R12.0_8, H-Death 2.5 and AERA alpha11, run by the compare job of
# a55x-recovery-build.yml. It reads images only: nothing here touches a phone.
#   stock       stock vendor_boot and scsc_wlan.ko of both models (GH_TOKEN reads the stock releases)
#   references  the published images, each found by its pinned SHA-256 or marked unavailable,
#               and the release string of the pinned Thanatos kernel
#   report      tools/a55x_vendor_boot_report.py over every image present
#   smoke       each OrangeFox and TWRP selector under qemu, with the bank it must pick
#   summary     the run summary
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
pins=$root/recovery/a55x/pins.json
work=$RUNNER_TEMP/a55x-compare
artifacts=$RUNNER_TEMP/a55x-artifacts
output=$GITHUB_WORKSPACE/a55x-comparison
inputs=$output/inputs.txt
models=(SM-A556B SM-A556E)
flavors=(orangefox twrp hdeath aera)
mkdir -p "$work" "$output"

pin() {
    jq -er "$1" "$pins"
}

record() {
    printf '%s\n' "$1" >> "$inputs"
}

check_sha256() {
    [[ $(sha256sum "$1" | cut -d ' ' -f 1) == "$2" ]]
}

stock() {
    local model tag expected download candidate archive extract wlan found
    df -h "$work"
    for model in "${models[@]}"; do
        case $model in
            SM-A556B) tag=stock-a556b-byi1 ;;
            SM-A556E) tag=stock-a556e-byi4 ;;
        esac
        expected=$(jq -er --arg model "$model" '.profiles[$model].stock_archive_sha256' "$root/references/eb-beta1.json")
        wlan=$(pin ".comparison.stock_scsc_wlan_sha256[\"$model\"]")
        download=$(mktemp -d)
        gh release download "$tag" -R DeathThoughts/deathui-a55-integration -p '*.zip' -D "$download"
        archive=
        for candidate in "$download"/*.zip; do
            check_sha256 "$candidate" "$expected" || continue
            archive=$candidate
            break
        done
        test -n "$archive"
        # unpack checks the archive and each partition against the frozen pins.
        python3 "$root/recovery/a55x/build_image.py" unpack "$model" compare "$work/stock/$model" /dev/null "$archive"
        rm -rf -- "${download:?}"
        extract=$work/stock/$model/vendor_dlkm
        fsck.erofs --extract="$extract" "$work/stock/$model/vendor_dlkm.img" > /dev/null
        mapfile -t found < <(find "$extract" -type f -name scsc_wlan.ko)
        if [[ ${#found[@]} != 1 ]]; then
            echo "expected one scsc_wlan.ko in the $model vendor_dlkm, found ${#found[@]}" >&2
            return 1
        fi
        check_sha256 "${found[0]}" "$wlan"
        cp -- "${found[0]}" "$work/stock/$model/scsc_wlan.ko"
        rm -rf -- "${extract:?}" "$work/stock/$model/vendor_dlkm.img"
        record "$expected  $model stock archive ($tag)"
        record "$(sha256sum "$work/stock/$model/vendor_boot.img" | cut -d ' ' -f 1)  $model stock vendor_boot.img"
        record "$wlan  $model stock scsc_wlan.ko"
    done
}

orangefox_r12() {
    local url sha256 member bytes image_sha256 download image=$work/references/orangefox-r12.0_8.img
    url=$(pin .comparison.orangefox_r12_0_8.url)
    sha256=$(pin .comparison.orangefox_r12_0_8.sha256)
    member=$(pin .comparison.orangefox_r12_0_8.image_path)
    bytes=$(pin .comparison.orangefox_r12_0_8.image_bytes)
    image_sha256=$(pin .comparison.orangefox_r12_0_8.image_sha256)
    download=$(mktemp -d)
    if curl -fsSL --retry 3 -o "$download/fox.zip" "$url" && check_sha256 "$download/fox.zip" "$sha256" &&
        python3 -I "$root/tools/a55x_find_image.py" --depth 1 --sha256 "$image_sha256" --size "$bytes" \
            --output "$image" "$download/fox.zip"; then
        record "$image_sha256  OrangeFox R12.0_8 $member (zip $sha256)"
    else
        rm -f -- "$image"
        record "unavailable  OrangeFox R12.0_8 (zip $sha256 from $url)"
    fi
    rm -rf -- "${download:?}"
}

# The image of a pinned GitHub release: github_release PIN LABEL NAME
github_release() {
    local label=$2 image=$work/references/$3.img repository tag bytes image_sha256 download name size assets=()
    repository=$(pin ".comparison.$1.repository")
    tag=$(pin ".comparison.$1.tag")
    bytes=$(pin ".comparison.$1.image_bytes")
    image_sha256=$(pin ".comparison.$1.image_sha256")
    download=$(mktemp -d)
    # The asset names are not pinned, only the image's own hash: every asset up to 512 MiB is
    # searched as it is and inside its archives.
    while IFS=$'\t' read -r name size; do
        if [[ -z $name || $name == */* || $name == .* || ! $size =~ ^[0-9]{1,12}$ ]]; then
            echo "skipping asset with an unusual name or size: $name" >&2
        elif ((size > 512 * 1024 * 1024)); then
            echo "skipping asset $name: $size bytes" >&2
        elif gh release download "$tag" -R "$repository" -p "$name" -D "$download"; then
            assets+=("$download/$name")
        fi
    done < <(gh release view "$tag" -R "$repository" --json assets --jq '.assets[] | [.name, .size] | @tsv' || true)
    if ((${#assets[@]})) && python3 -I "$root/tools/a55x_find_image.py" --sha256 "$image_sha256" \
        --size "$bytes" --output "$image" "${assets[@]}"; then
        record "$image_sha256  $label ($repository $tag)"
    else
        rm -f -- "$image"
        record "unavailable  $label ($repository $tag, image $image_sha256)"
    fi
    rm -rf -- "${download:?}"
}

# The selector's Thanatos row and the smoke test both rest on this release string, so it is read
# from the pinned kernel itself. A changed file fails the job; an unreachable one is only noted.
thanatos() {
    local url sha256 member image_sha256 release download
    url=$(pin .thanatos_1_2.url)
    sha256=$(pin .thanatos_1_2.sha256)
    member=$(pin .thanatos_1_2.image_path)
    image_sha256=$(pin .thanatos_1_2.image_sha256)
    release=$(pin .thanatos_1_2.uname_release)
    download=$(mktemp -d)
    if curl -fsSL --retry 3 -o "$download/thanatos.zip" "$url"; then
        if ! check_sha256 "$download/thanatos.zip" "$sha256" ||
            ! unzip -p "$download/thanatos.zip" "$member" > "$download/Image" ||
            ! check_sha256 "$download/Image" "$image_sha256" ||
            ! grep -aqF "Linux version $release " "$download/Image"; then
            echo "Thanatos 1.2 does not match its pins ($url)" >&2
            return 1
        fi
        record "$image_sha256  Thanatos 1.2 $member, Linux version $release (zip $sha256)"
    else
        record "unavailable  Thanatos 1.2 (zip $sha256 from $url)"
    fi
    rm -rf -- "${download:?}"
}

references() {
    mkdir -p "$work/references"
    orangefox_r12
    github_release hdeath_2_5 'H-Death 2.5' hdeath-2.5
    github_release aera_alpha11 'AERA alpha11' aera-alpha11
    thanatos
}

# Every CI artifact present, as "flavor model directory", where the model of an image for both phones is
# "unified". A build that failed has none.
# Each consumer checks the artifact's own SHA256SUMS first, so a damaged download is not used.
built() {
    local flavor model directory
    for flavor in "${flavors[@]}"; do
        for model in unified "${models[@]}"; do
            directory=$artifacts/a55x-$flavor-$model-offline
            [[ -f $directory/vendor_boot.img ]] && printf '%s %s %s\n' "$flavor" "$model" "$directory"
        done
    done
    return 0
}

label() {
    case $1 in
        orangefox) echo 'OrangeFox CI' ;;
        twrp) echo 'TWRP CI' ;;
        hdeath) echo 'H-Death CI' ;;
        aera) echo 'AERA CI' ;;
    esac
}

report() {
    local args=() phones model flavor directory name title
    for model in "${models[@]}"; do
        args+=(--stock "$model=$work/stock/$model/vendor_boot.img"
            --stock-wlan "$model=$work/stock/$model/scsc_wlan.ko")
    done
    while read -r flavor model directory; do
        (cd "$directory" && sha256sum -c --quiet SHA256SUMS)
        record "$(sha256sum "$directory/vendor_boot.img" | cut -d ' ' -f 1)  $(label "$flavor") $model vendor_boot.img"
        phones=("$model")
        if [[ $model == unified ]]; then phones=("${models[@]}"); fi
        for model in "${phones[@]}"; do
            args+=(--image "$(label "$flavor"):$model=$directory/vendor_boot.img")
        done
    done < <(built)
    while read -r name title; do
        [[ -f $work/references/$name.img ]] || continue
        for model in "${models[@]}"; do
            args+=(--image "$title:$model=$work/references/$name.img")
        done
    done <<< $'orangefox-r12.0_8 OrangeFox R12.0_8\nhdeath-2.5 H-Death 2.5\naera-alpha11 AERA alpha11'
    # What each CI image lacks or adds against its own project's release. TWRP has none for this phone.
    args+=(--release 'OrangeFox CI=OrangeFox R12.0_8' --release 'H-Death CI=H-Death 2.5'
        --release 'AERA CI=AERA alpha11')
    python3 -s -E "$root/tools/a55x_vendor_boot_report.py" "${args[@]}" --output "$output"
}

smoke() {
    local args=() flavor model directory name case fox=$work/references/orangefox-r12.0_8.img
    while read -r flavor model directory; do
        [[ $flavor == orangefox || $flavor == twrp ]] || continue
        (cd "$directory" && sha256sum -c --quiet SHA256SUMS)
        name=$flavor-$model
        args+=(--image "$name=$directory/vendor_boot.img"
            --expect "$name:lineageos=6.1.177-g8037df8b3a8c")
        # Thanatos 1.2 needs the stock scsc_mx of the 6.1.93 bank, and an unknown kernel
        # falls back to that bank instead of stopping the boot.
        for case in stock thanatos unknown; do
            args+=(--expect "$name:$case=6.1.93-android14-11")
        done
    done < <(built)
    if [[ -f $fox ]]; then
        # Control: the official selector sends Thanatos to the LineageOS bank and stops on an unknown kernel.
        args+=(--image "orangefox-r12.0_8=$fox"
            --expect orangefox-r12.0_8:stock=6.1.93-android14-11
            --expect orangefox-r12.0_8:thanatos=6.1.177-g8037df8b3a8c
            --expect orangefox-r12.0_8:lineageos=6.1.177-g8037df8b3a8c
            --expect orangefox-r12.0_8:unknown=stopped)
    fi
    if ((${#args[@]} == 0)); then
        echo 'no OrangeFox or TWRP image to run' >&2
        return 1
    fi
    args+=(--release "thanatos=$(pin .thanatos_1_2.uname_release)")
    # unshare and chroot need root; the images are only unpacked into a private work directory.
    sudo python3 -s -E "$root/tools/a55x_selector_smoke.py" "${args[@]}" --output "$output"
}

summary() {
    local file
    {
        echo '# A55x recovery comparison'
        echo
        echo 'Unofficial CI test builds. Compiled and checked offline only; not tested on a phone.'
        echo
        if [[ -f $inputs ]]; then
            echo '## Inputs (SHA-256)'
            echo
            echo '```'
            cat "$inputs"
            echo '```'
            echo
        fi
        for file in selector-smoke.md report.md; do
            if [[ -f $output/$file ]]; then
                cat "$output/$file"
            else
                echo "_${file} was not produced; see the step log._"
            fi
            echo
        done
    } >> "${GITHUB_STEP_SUMMARY:-/dev/stdout}"
}

case ${1:-} in
    stock | references | report | smoke | summary) "$1" ;;
    *)
        echo 'usage: compare_ci.sh stock|references|report|smoke|summary' >&2
        exit 2
        ;;
esac
