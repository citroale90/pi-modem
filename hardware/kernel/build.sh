#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Compila in una cartella separata. Non scrive sul sistema o sul boot.
# Build into a separate directory. Never install on the host or edit its boot.
set -euo pipefail

case ${1:-build} in
    --help|-h)
        echo "bash build.sh [--check | --prepare | build]"
        echo "Linux ARM64 or cross compiler. JOBS=2 by default. See README.md."
        exit 0 ;;
    --check|--prepare|build) ;;
    *) exit 2 ;;
esac
[[ $# -le 1 ]] || exit 2
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
release='7.3.10wifi-rt'
archive="linux-$release.tar.gz"
source_dir="linux-$release"
work="out-$release"
jobs=${JOBS:-2}
[[ $jobs =~ ^[1-9][0-9]*$ ]] || exit 2
export PATH="$PATH:/usr/sbin:/sbin"

# Verifica la ricetta e i sorgenti prima di estrarli.
# In a repository checkout, fetch only the archive member from the matching release.
verify() {
    printf '%s  %s\n' "$1" "$2" | sha256sum --check -
}
verify 88ac489429198ef02f844a92109316ad3cc7a57fcd0376509983d2bcbd735708 config-rt
verify d38194707d49e3a63493d5dff689969cbcfe2fdcd1b3cc52e63c72d05c27cc5a vl805-pi5.patch
if [[ ! -f $archive ]]; then
    tmp=$(mktemp "./$archive.XXXXXX")
    trap 'unlink "$tmp" 2>/dev/null || true' EXIT
    curl -fL --proto '=https' --proto-redir '=https' \
        'https://github.com/citroale90/pi-modem/releases/download/kernel-7.3.10wifi-rt/pi-modem-7.3.10wifi-rt-source.tar' |
        tar -xOf - "pi-modem-7.3.10wifi-rt-source/$archive" > "$tmp"
    verify b4c99e0bd0ee1b659da7e702b929873ccd97a48eed66984a854fd761b2b3dcab "$tmp"
    mv "$tmp" "$archive"
    trap - EXIT
fi
verify b4c99e0bd0ee1b659da7e702b929873ccd97a48eed66984a854fd761b2b3dcab "$archive"
[[ ${1:-build} != --check ]] || exit 0

# Una nuova directory per ogni build. WORKDIR può essere un disco dedicato.
# Start with a new directory. No source patches are needed after extraction.
[[ $(uname -s) == Linux && $EUID -ne 0 ]] || { echo "Use an unprivileged Linux account." >&2; exit 1; }
root=$PWD
work=${WORKDIR:-$PWD/$work}
[[ $work == /* && $work != *[[:space:]]* ]] || { echo "Use an absolute WORKDIR without spaces." >&2; exit 1; }
mkdir -- "$work"
tar --no-same-owner -xzf "$archive" -C "$work"
cd "$work"
verify 765aa56700d01aedaa6228775425dd1c645ec8b6fb388b48de8d7348c442d361 "$source_dir/drivers/usb/host/xhci-pci.c"
out="$work/build"
stage="$work/stage"
mkdir "$out" "$stage"
cp "$root/config-rt" "$out/.config"

# Come nella build di riferimento. Reference compiler and build metadata.
export ARCH=arm64 CROSS_COMPILE=${CROSS_COMPILE-aarch64-linux-gnu-}
export KCFLAGS=-mtune=cortex-a76 LOCALVERSION='' LC_ALL=C TZ=UTC
export KBUILD_BUILD_USER=pi KBUILD_BUILD_HOST=pi-lab KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='Sun Dec 27 19:58:51 UTC 2026'
unset KERNELRELEASE KBUILD_OUTPUT
kernel_make() {
    # Deactivate optional pahole detection as in the original non-BTF build.
    make --no-print-directory -C "$source_dir" O="$out" PAHOLE=/dev/null "$@"
}
kernel_make olddefconfig
actual=$(kernel_make -s kernelrelease)
[[ $actual == "$release" ]] || { echo "Unexpected release $actual" >&2; exit 1; }
grep -qx 'CONFIG_PREEMPT_RT=y' "$out/.config"
grep -qx 'CONFIG_ARM64_16K_PAGES=y' "$out/.config"
if ! cmp -s "$root/config-rt" "$out/.config"; then
    "$source_dir/scripts/diffconfig" "$root/config-rt" "$out/.config"
    echo "Configuration drift. Use the reference compiler or review a separate build." >&2
    exit 1
fi
echo "OK $actual"
[[ ${1:-build} != --prepare ]] || exit 0

kernel_make -j"$jobs" Image.gz modules dtbs
kernel_make -j"$jobs" INSTALL_MOD_PATH="$stage" INSTALL_MOD_STRIP=1 modules_install
mod="$stage/lib/modules/$release"
[[ ! -L "$mod/build" ]] || unlink "$mod/build"
[[ ! -L "$mod/source" ]] || unlink "$mod/source"
depmod -b "$stage" -e -F "$out/System.map" "$release" 2>"$work/depmod.log"
depmod -b "$stage" -e -E "$out/Module.symvers" "$release" 2>>"$work/depmod.log"
[[ ! -s $work/depmod.log ]] || { cat "$work/depmod.log" >&2; exit 1; }
count=$(find "$mod/kernel" -type f -name '*.ko.xz' | wc -l)
[[ $count -eq 1854 ]] || { echo "Unexpected module count $count" >&2; exit 1; }
mkdir "$stage/boot"
cp "$out/arch/arm64/boot/Image.gz" "$stage/boot/kernel_2712_rt.img"
cp "$out/arch/arm64/boot/dts/broadcom/bcm2712-rpi-5-b.dtb" "$stage/boot/bcm2712-rpi-5-b-rt.dtb"
printf 'OK %s modules, files in %s\n' "$count" "$stage"
