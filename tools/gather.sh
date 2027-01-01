#!/bin/sh
# Puts the archives that the machines packed into one folder, with one list of checksums: gather.sh linux|macos VERSION
# Reads build/parts and writes build/release. macOS has a list of its own, because it may come later, or not at all.
set -eu
cd "$(dirname "$0")/.."
version=$2
case "$1" in
    linux) systems="linux-arm64 linux-x86-64" list=SHA256SUMS ;;
    macos) systems="macos-arm64" list=SHA256SUMS-macos ;;
    *) echo "gather.sh linux|macos VERSION" >&2; exit 1 ;;
esac

rm -rf build/release
mkdir -p build/release
for system in $systems; do
    archive="moroi-$version-$system.tar.gz"
    part="build/parts/release-$system"
    [ -d "$part" ] || part=build/parts # Where a single part lands without a folder of its own.
    cp "$part/$archive" build/release/
    grep -F "  $archive" "$part/SHA256SUMS" >> "build/release/$list"
done
cd build/release
sha256sum -c "$list"
