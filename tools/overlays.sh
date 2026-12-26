#!/usr/bin/env bash
# overlays.sh AAPT2 ROOT FOLDER...: every package in the folders of ROOT that changes settings of another package: what it
# is for, and its values.
set -euo pipefail
aapt2=$1 root=$2; shift 2
cd "$root"
find "$@" -name '*.apk' -size -1000k | sort | while read -r apk; do
  about=$("$aapt2" dump xmltree --file AndroidManifest.xml "$apk" | grep -A 9 'E: overlay' || true)
  [[ $about ]] || continue
  echo "== /$apk"
  sed -nE 's/^.*:(target(Package|Name)|priority|isStatic|category|requiredSystemProperty(Name|Value))\([^)]*\)=(.*)$/  \1 \4/p' <<< "$about"
  "$aapt2" dump resources "$apk"
done
