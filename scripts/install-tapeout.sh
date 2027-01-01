#!/bin/bash
# Incremental layer for a pinned SKY130A worker. Reuse the signoff downloads.
set -euo pipefail
cd "$(dirname "$0")/.."
cache=${SKY_CACHE:-"$PWD/eda/signoff-cache"}
if ! docker image inspect silicon-sky-signoff:1 >/dev/null 2>&1 || ! test -f "$cache/sky130_fd_io.tar.zst" || ! test -f "$cache/common.tar.zst" || ! test -f "$cache/sky130_fd_sc_hd.tar.zst"; then
    bash scripts/install-signoff.sh
fi
cache=$(realpath "$cache")
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cd "$cache"
sha256sum -c - <<'SUMS'
970d671d28ffcc4dcc9bc9c22d5ed3924c4ec308751fa8536b195eb2d60c3209  common.tar.zst
209dc12c8375ba98465713bd85200db76e003da578c2b54fa3be2edf8b184082  sky130_fd_io.tar.zst
0612e9d8f5bab0a9d44fc429e31920302ef483b3e7832639fc23442970384013  sky130_fd_sc_hd.tar.zst
SUMS
mkdir "$stage/sky"
cd "$stage/sky"
io=sky130A/libs.ref/sky130_fd_io
hd=sky130A/libs.ref/sky130_fd_sc_hd
tar --zstd -xf "$cache/common.tar.zst" sky130A/libs.tech/openlane/rules.openrcx.sky130A.{min,nom,max}.calibre
tar --zstd -xf "$cache/sky130_fd_sc_hd.tar.zst" "$hd"/techlef/sky130_fd_sc_hd__{min,nom,max}.tlef
tar --zstd -xf "$cache/sky130_fd_io.tar.zst" "$io"/lef/sky130_ef_io.lef "$io"/gds/sky130_{fd_io,ef_io,ef_io__gpiov2_pad_wrapped,ef_io__connect_vcchib_vccd_and_vswitch_vddio_slice_20um}.gds "$io"/verilog/sky130_{fd,ef}_io.v "$io"/lib/sky130_ef_io__gpiov2_pad_wrapped_{ss_ss_100C_1v60_3v00,tt_tt_025C_1v80_3v30}.lib
cd "$stage"
chmod -R a+rX sky
printf 'FROM silicon-sky-signoff:1\nCOPY sky/ /opt/sky/\n' > Dockerfile
docker build --network=none --pull=false -t silicon-sky-tapeout:1 .
