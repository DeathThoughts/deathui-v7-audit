#!/usr/bin/env bash
# Opens the modules (APEX) of two systems, so that the other tools can compare what is inside them.
#   modules.sh OURS REFERENCE DIRECTORY
# OURS and REFERENCE are the folders with the .apex and .capex files. Every module that differs is mounted read-only as
# DIRECTORY/ours/NAME and DIRECTORY/there/NAME. Prints one line for each module. Needs root for the mounts.
set -euo pipefail
ours=$1
there=$2
out=$3
mkdir -p "$out"/{ours,there,images}

# A compressed module holds the real one, and that one holds the image of its files.
open() {
    local file=$1 side=$2 name=$3 image=$out/images/$2-$3
    if [[ $'\n'$(unzip -Z1 "$file")$'\n' == *$'\n'original_apex$'\n'* ]]; then
        unzip -p "$file" original_apex > "$image.apex"
        unzip -p "$image.apex" apex_payload.img > "$image.img"
        rm "$image.apex"
    else
        unzip -p "$file" apex_payload.img > "$image.img"
    fi
    mkdir -p "$out/$side/$name"
    mount -o loop,ro,nodev,nosuid,noexec "$image.img" "$out/$side/$name"
}

for file in "$ours"/*.apex "$ours"/*.capex; do
    [[ -f $file ]] || continue
    base=${file##*/}
    if [[ ! -f $there/$base ]]; then
        echo "only ours  $base"
    elif cmp -s "$file" "$there/$base"; then
        echo "same       $base"
    else
        name=${base%.*}
        if open "$file" ours "$name" && open "$there/$base" there "$name"; then
            echo "differs    $base $(stat -c %s "$file") > $(stat -c %s "$there/$base")"
            # Which files differ, by name and size only.
            diff -rq --no-dereference "$out/ours/$name" "$out/there/$name" 2> /dev/null |
                sed -e "s#$out/ours/$name#ours#g" -e "s#$out/there/$name#there#g" -e 's/^/             /' | head -n 60 || true
        else
            echo "not opened $base"
        fi
    fi
done
for file in "$there"/*.apex "$there"/*.capex; do
    [[ -f $file && ! -f $ours/${file##*/} ]] && echo "only there ${file##*/}"
done
exit 0
