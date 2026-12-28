#!/usr/bin/env bash
# Builds the kernel for one of the root managers in kernel/pins.json.
#   kernel_image.sh MANAGER WORK
# MANAGER is the name in the zip, for example KSUNext. WORK has the merged source (src), the compiler (clang), the
# settings of the stock kernel (stock.config) and the certificates of its modules (stock_gki.pem). The Image goes to
# WORK/out. The first build there compiles everything, and the next one only the root driver and what contains it.
set -euo pipefail
manager=$1
work=$2
src=$work/src
out=$work/out
pins=$(dirname "$0")/../kernel/pins.json
pin() { jq -r --arg manager "$manager" ".managers[] | select(.zip == \$manager) | $1" "$pins"; }
[[ -n $(pin .name) ]] || { echo "kernel/pins.json has no manager $manager"; exit 2; }
repo=$(pin '.repo // empty')
driver=$(pin '.driver // empty')
version=$(jq -er .lts_version "$pins")
suffix=$(jq -er .release_suffix "$pins")
readarray -t variables < <(pin '.make // [] | .[]')
build=(make -C "$src" O="$out" ARCH=arm64 LLVM="$work/clang/bin/" LOCALVERSION="$suffix" "${variables[@]}")

# drivers/kernelsu is a link to this folder. Without root it stays as it is, because the menu of settings needs it.
mkdir -p "$out"
if [[ -n $repo ]]; then
    rm -rf "$src/KernelSU" "$out/drivers/kernelsu"
    # With the history: the drivers count their commits for the version number.
    git clone -q --filter=blob:none --no-checkout "$repo" "$src/KernelSU"
    git -C "$src/KernelSU" checkout -q "$(pin .commit)"
fi
test -e "$src/drivers/kernelsu/Kconfig"

# The settings of the stock kernel, without Samsung's protections. The debug settings stay as on stock: without BTF,
# struct module loses two fields and no stock module loads.
protections=(UH RKP KDP SECURITY_DEFEX PROCA FIVE SECURITY_DSMS)
if [[ -n $repo ]]; then options=(-e KSU) root=y; else options=(-d KSU) root=; fi
for option in "${protections[@]}" WERROR; do
    options+=(-d "$option")
done
cp "$work/stock.config" "$out/.config"
"$src/scripts/config" --file "$out/.config" "${options[@]}" \
    --set-str SYSTEM_TRUSTED_KEYS "$work/stock_gki.pem"
"${build[@]}" olddefconfig
for option in "${protections[@]}"; do
    if grep -qE "^CONFIG_$option=" "$out/.config"; then echo "::error::CONFIG_$option is still on"; exit 1; fi
done
for option in MODULES MODVERSIONS MODULE_SIG MODULE_SIG_PROTECT DEBUG_INFO_BTF_MODULES MODULE_ALLOW_BTF_MISMATCH; do
    grep -qx "CONFIG_$option=y" "$out/.config"
done
[[ $(sed -n 's/^CONFIG_KSU=//p' "$out/.config") == "$root" ]]
# Root hiding (SUSFS) and patches from outside (KPM) stay out.
if grep -E '^CONFIG_(KPM|KSU_SUSFS)' "$out/.config"; then exit 1; fi
# SELinux stays exactly as on stock, so the kernel enforces it.
diff <(grep '^CONFIG_SECURITY_SELINUX' "$work/stock.config" | sort) \
    <(grep '^CONFIG_SECURITY_SELINUX' "$out/.config" | sort)
diff <(grep '^CONFIG_' "$work/stock.config" | grep -v SYSTEM_TRUSTED_KEYS | sort) \
    <(grep '^CONFIG_' "$out/.config" | grep -v SYSTEM_TRUSTED_KEYS | sort) |
    grep '^[<>]' > "$work/settings-$manager.txt" || true

# -k: go on after an error, so that one run names all of them.
if ! "${build[@]}" -k -j"$(nproc)" Image > "$work/build-$manager.log" 2>&1; then
    grep -nE -A3 '(^|[^a-z_])error:|undefined symbol|Error [0-9]' "$work/build-$manager.log" | head -n 120
    exit 1
fi
grep -x "$version$suffix" "$out/include/config/kernel.release"
test -s "$out/vmlinux.symvers"
# The driver says this at every start. The app shows the number and compares it with the one that it needs.
grep -aoE 'welcome to KernelSU version [0-9]+' "$out/arch/arm64/boot/Image" | sort -u > "$work/driver.txt" || true
diff "$work/driver.txt" <(if [[ -n $driver ]]; then echo "welcome to KernelSU version $driver"; fi)
echo "$manager: $(pin .name) on Linux $version"
