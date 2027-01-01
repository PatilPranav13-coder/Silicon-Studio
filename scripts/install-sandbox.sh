#!/bin/bash
# Minimal local simulator image for Debian trixie x86-64 hosts.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
curl -fLsS https://deb.debian.org/debian/pool/main/i/iverilog/iverilog_12.0-2+b1_amd64.deb -o iv.deb
echo 'febe027d2d3f5a7e570844d55758339ab5490acc09f404f214a8719d89d07056  iv.deb' | sha256sum -c -
dpkg-deb -x iv.deb root
mkdir -p root/bin root/tmp
chmod 1777 root/tmp
for tool in sh tar cat; do cp -L "/bin/$tool" "root/bin/$tool"; done
for lib in $(ldd root/bin/* root/usr/bin/{iverilog,vvp} root/usr/lib/x86_64-linux-gnu/ivl/{ivl,ivlpp,*.vpi,*.tgt} 2>/dev/null | awk '/^\s*\// && !/:$/ {print $1} /=> \//{print $3}'|sort -u) /lib64/ld-linux-x86-64.so.2; do
  cp -L --parents "$lib" root/
done
chmod -R a+rX root
tar -C root -cf - . | docker import - silicon-iverilog:12
