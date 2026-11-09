#!/usr/bin/env bash
# Build Slurm .debs from the SchedMD tarball (Ubuntu 22.04 ships only 21.08, end of life).
# Usage on a build node: bash build_slurm.sh [version]; debs land in /root/slurm-build/debs/.
set -euo pipefail
VER=${1:-26.05.5}
WORK=/root/slurm-build
export DEBIAN_FRONTEND=noninteractive
mkdir -p "$WORK/debs" && cd "$WORK"
apt-get update -q
apt-get install -y -q build-essential fakeroot devscripts equivs wget bzip2
[ -f "slurm-$VER.tar.bz2" ] || wget -q "https://download.schedmd.com/slurm/slurm-$VER.tar.bz2"
rm -rf "slurm-$VER" && tar xjf "slurm-$VER.tar.bz2"
cd "slurm-$VER"
mk-build-deps -i -r -t "apt-get -y -q --no-install-recommends" debian/control
debuild -b -uc -us -j"$(nproc)" >"$WORK/build.log" 2>&1
mv ../*.deb "$WORK/debs/"
ls "$WORK/debs"
