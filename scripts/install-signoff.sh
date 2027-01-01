#!/bin/bash
# Extend the local physical image with a pinned open_pdks subset and LVS tools.
set -euo pipefail
cd "$(dirname "$0")/.."
docker image inspect silicon-physical:1 >/dev/null
cache=${SKY_CACHE:-"$PWD/eda/signoff-cache"}
mkdir -p "$cache"
cache=$(realpath "$cache")
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cd "$stage"
get() {
    local url=$1 name=$2
    if [ ! -f "$cache/$name" ]; then
        curl -fsSL --retry 3 --max-time 420 "$url" -o "$stage/$name"
        mv "$stage/$name" "$cache/$name"
    fi
    echo "$3  $cache/$name" | sha256sum -c -
}
volare=https://github.com/chipfoundry/volare/releases/download/sky130-0fe599b2afb6708d281543108caf8310912f54af
debian=https://deb.debian.org/debian/pool/main
get "$volare/common.tar.zst" common.tar.zst 970d671d28ffcc4dcc9bc9c22d5ed3924c4ec308751fa8536b195eb2d60c3209
get "$volare/sky130_fd_io.tar.zst" sky130_fd_io.tar.zst 209dc12c8375ba98465713bd85200db76e003da578c2b54fa3be2edf8b184082
get "$volare/sky130_fd_sc_hd.tar.zst" sky130_fd_sc_hd.tar.zst 0612e9d8f5bab0a9d44fc429e31920302ef483b3e7832639fc23442970384013
get "$debian/m/magic/magic_8.3.703-1_amd64.deb" magic_8.3.703-1.deb feb754ff0b2f828ae8dedb764fcb78e4bd9e8a9c732fac02e709e982194de381
get "$debian/n/netgen-lvs/netgen-lvs_1.5.133-1.2_amd64.deb" netgen-lvs_1.5.133-1.2.deb 8aace67049d3b49b9d7f45583a7c93e35aed000da1c2118b37c61c2cb2021deb
get "$debian/g/glibc/libc6_2.44-7_amd64.deb" libc.deb cc840db481ca03b3f9f124e099248c39ffc77355b81fffc194f9a8333badc0a0
mkdir -p build/root/opt/sky
target=$stage/build/root/opt/sky
dpkg-deb -x "$cache/magic_8.3.703-1.deb" software
dpkg-deb -x "$cache/netgen-lvs_1.5.133-1.2.deb" software
dpkg-deb -x "$cache/libc.deb" newer
cp -r software/usr/lib/x86_64-linux-gnu/magic "$target/"
cp -r software/usr/lib/netgen build/root/usr-netgen
# Use the newer loader only for Magic. All other processes use the base image.
mkdir "$target/runtime"
cp newer/usr/lib/x86_64-linux-gnu/{libc.so.6,libm.so.6,ld-linux-x86-64.so.2} "$target/runtime/"
sed -i 's@/usr/lib/netgen/tcl@/usr-netgen/tcl@g' build/root/usr-netgen/tcl/netgen.tcl
cp -L /usr/bin/tclsh8.6 "$target/tclsh"
deps=$(ldd "$target"/magic/tcl/{magicdnull,tclmagic.so} "$target/tclsh" build/root/usr-netgen/tcl/tclnetgen.so 2>/dev/null || true)
for lib in $(echo "$deps" | awk '/=> \//{print $3}'|sort -u); do cp -L --parents "$lib" build/root; done
cd "$target"
tar --zstd -xf "$cache/common.tar.zst" sky130A/libs.tech/magic sky130A/libs.tech/netgen/sky130A_setup.tcl
tar --zstd -xf "$cache/sky130_fd_io.tar.zst" sky130A/libs.ref/sky130_fd_io/gds/sky130_ef_io__bare_pad.gds
hd=sky130A/libs.ref/sky130_fd_sc_hd
tar --zstd -xf "$cache/sky130_fd_sc_hd.tar.zst" "$hd"/lib/sky130_fd_sc_hd__{ss_100C_1v60,ff_n40C_1v95,tt_025C_1v80}.lib "$hd"/cdl/sky130_fd_sc_hd.cdl "$hd"/spice/sky130_fd_sc_hd.spice
cd "$stage/build"
chmod -R a+rX root
printf 'FROM silicon-physical:1\nCOPY root/ /\n' > Dockerfile
docker build --network=none --pull=false -t silicon-sky-signoff:1 .
