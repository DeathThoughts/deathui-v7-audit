#!/usr/bin/env bash
# Fetch inputs of the pack into a directory, each named after its SHA-256. build_pack.py checks them.
#   fetch.sh DIRECTORY images|recoveries|downloads...
# gh needs a token that can read the repository's Actions artifacts.
set -euo pipefail
shopt -s nullglob
root=$(cd "$(dirname "$0")/.." && pwd)
repository=neguinmaisbrabo-design/deathui-v7-audits
inputs=$1
shift
mkdir -p "$inputs"
work=$(mktemp -d -p "$inputs/..")
trap 'rm -rf "$work"' EXIT

keep() {
    local file
    for file; do
        mv "$file" "$inputs/$(sha256sum < "$file" | cut -c 1-64)"
    done
}

artifact() {
    gh api "repos/$repository/actions/artifacts/$1/zip" > "$work/artifact.zip"
}

for what; do
    case $what in
        images)
            artifact "$(jq -er .package.artifact "$root/references/eb-beta1.json")"
            python3 "$root/tools/eb_release.py" --package "$work/artifact.zip"
            unzip -q "$work/artifact.zip" '*-OFFLINE.*' -d "$work/images"
            rm "$work/artifact.zip"
            python3 "$root/pack/patch_system.py" "$work/images/system-OFFLINE.img"
            keep "$work"/images/*
            ;;
        recoveries)
            while read -r id; do
                artifact "$id"
                unzip -q "$work/artifact.zip" -d "$work/$id"
                keep "$work/$id"/{*.img,*.zip}
            done < <(jq -er '.recoveries[]' "$root/pack/pack.json")
            ;;
        downloads)
            mkdir "$work/downloads"
            jq -er '.downloads[]' "$root/pack/pack.json" |
                (cd "$work/downloads" && xargs curl -fsSL --retry 3 --parallel --remote-name-all)
            keep "$work"/downloads/*
            ;;
        *)
            echo "unknown input: $what" >&2
            exit 2
            ;;
    esac
done
