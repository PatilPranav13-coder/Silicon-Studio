#!/bin/bash
# Local Debian 13 x86-64 build. No system package modifications.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p eda
version=26Q4-5229-g4460b8d2ae
curl -fsSL --retry 2 "https://github.com/The-OpenROAD-Project/OpenROAD/releases/download/$version/openroad-$version-linux-x86_64.tar.gz" -o "$tmp/road.tgz"
echo "a20819df2b352e250c42b5aa1cab2b82e549b64a469291f17dc2911f5f039852  $tmp/road.tgz" | sha256sum -c -
tar -xzf "$tmp/road.tgz" -C eda
for path in y/yosys/yosys_0.52-2 b/berkeley-abc/berkeley-abc_1.01+20221019git70cb339+dfsg-4; do
  curl -fsSL --retry 2 "https://deb.debian.org/debian/pool/main/${path}_amd64.deb" -o "$tmp/tool.deb"
  case $path in
    y/*) sum=c950e58a1f554546a91602e5124eb05019a92040e57b0aaa43cf33b032ee9c40 ;;
    b/*) sum=647287c7cfe518af90dbfea71316484aa0ca7cdac130450a1a17b9030a118e58 ;;
  esac
  echo "$sum  $tmp/tool.deb" | sha256sum -c -
  dpkg-deb -x "$tmp/tool.deb" eda
done
# The wheel also ships a data/klayout/py.typed file. pip --target --upgrade
# can replace the whole package with that directory. Install into a fresh
# prefix so the data files stay separate, then verify the worker import path.
python -m pip install --ignore-installed --no-deps --only-binary=:all: --prefix "$tmp/klayout" klayout==0.30.14
package=$(find "$tmp/klayout" -path '*/klayout/__init__.py' -print -quit)
test -n "$package"
site=${package%/klayout/__init__.py}
PYTHONPATH="$site" python -S -c 'import klayout.db, klayout.rdb; assert klayout.db.__version__ == "0.30.14"'
mkdir -p eda/py
cp -a "$site"/. eda/py/
python scripts/pack-tools.py
python pdks.py install nangate45
python pdks.py install sky130hd
