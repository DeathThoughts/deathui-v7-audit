#!/usr/bin/env bash
set -euo pipefail

stock=$RUNNER_TEMP/a55x-stock
expected=$(jq -er --arg model "$MODEL" '.profiles[$model].stock.vendor.sha256' references/eb-beta1.json)
if [[ -f $stock/vendor.img ]]; then
    printf '%s  %s\n' "$expected" "$stock/vendor.img" | sha256sum -c -
    exit
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
case "$MODEL" in
    SM-A556B)
        prefix=particao.completa.a556b
        checksums=(
            6cf42b64ac79141e31b1e0551db1effd58962ef460eaf1553fc52fe1737cddd2
            dfb063b901b61d0ea989a93c8e21447ed4d32eaf229e40b2903f7cdcb78d4b39
            0da971e9f8397fe459e84448f4625ad609333197715d67e64a8f87b84e2b8a96
        )
        ;;
    SM-A556E)
        prefix=particoes.completas.a556e.zip
        checksums=(
            c8597b6db4deca9e9b9cc272b23535cde716e7df2a0565db85206d2ed5737619
            9b90f7815e6e2b90e8cb03b6b84684377f18f773b6b0a9647ad98d627326014d
            49801a2b3232869769e60ee9700e9a780a38e9653c47fbf1694bb51f169bcb66
        )
        ;;
esac
gh release download "$STOCK_TAG-super" -R neguinmaisbrabo-design/deathui-a55-integration \
    -p "$prefix.*" -D "$work"
unset GH_TOKEN
for i in 1 2 3; do
    printf '%s  %s\n' "${checksums[i-1]}" "$work/$prefix.00$i" | sha256sum -c -
done

python3 - "$work" "$prefix" <<'PYTHON'
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys

work = Path(sys.argv[1])
volumes = [work / f"{sys.argv[2]}.{number:03d}" for number in range(1, 4)]


def find_super(archive):
    listing = subprocess.run(["7z", "l", "-slt", "-ba", archive],
                             text=True, capture_output=True)
    if listing.returncode:
        return []
    rows = [dict(line.split(" = ", 1) for line in block.splitlines() if " = " in line)
            for block in re.split(r"\r?\n\s*\r?\n", listing.stdout)]
    return [(row["Path"], int(row["Size"])) for row in rows
            if PurePosixPath(row.get("Path", "").replace("\\", "/")).name.lower()
            in ("super.img", "super.img.lz4")
            and row.get("Size", "").isdigit() and 0 < int(row["Size"]) <= 16 * 1024**3]


archive = volumes[0]
matches = find_super(archive)
if not matches:
    archive = work / "joined.zip"
    with archive.open("xb") as output:
        for part in volumes:
            with part.open("rb") as source:
                shutil.copyfileobj(source, output, 8 * 1024 * 1024)
    matches = find_super(archive)
(member, size), = matches
target = work / PurePosixPath(member.replace("\\", "/")).name.lower()
with target.open("xb") as output:
    subprocess.run(["7z", "x", "-so", "-spd", archive, member], stdout=output, check=True)
if target.stat().st_size != size:
    raise ValueError("super image size did not match archive")
for volume in volumes:
    volume.unlink()
if archive == work / "joined.zip":
    archive.unlink()
PYTHON

if [[ -f $work/super.img.lz4 ]]; then
    lz4 -d "$work/super.img.lz4" "$work/super.img"
    rm "$work/super.img.lz4"
fi
if [[ $(od -An -tx1 -N4 "$work/super.img" | tr -d ' \n') == 3aff26ed ]]; then
    simg2img "$work/super.img" "$work/super.raw"
    rm "$work/super.img"
else
    mv "$work/super.img" "$work/super.raw"
fi
mkdir "$work/images"
python3 "$GITHUB_WORKSPACE/integration-source/scripts/lpunpack.py" "$work/super.raw" "$work/images" vendor
printf '%s  %s\n' "$expected" "$work/images/vendor.img" | sha256sum -c -
mv "$work/images/vendor.img" "$stock/vendor.img"
