#!/bin/sh
# Unpacks what tools/pack.sh packed, as someone who downloaded it would, and tries it: check_archive.sh FIXTURES
# The programs in it must be those in build/, which the other checks try, and must need nothing that this system doesn't bring.
set -eu
fixtures=$(cd "$1" && pwd)
cd "$(dirname "$0")/.."
build=$(pwd)/build
sum="sha256sum"
command -v sha256sum > /dev/null || sum="shasum -a 256"

there=$(mktemp -d)
trap 'rm -rf "$there"' EXIT
cp build/release/* "$there/"
cd "$there"
$sum -c SHA256SUMS
tar -xzf moroi-*.tar.gz
cd moroi-*/
for program in moroi moroi-server moroi-tui; do
    cmp "$program" "$build/$program"
    ./"$program" --help > /dev/null
    if [ "$(uname -s)" = Darwin ]; then
        needs=$(otool -L "$program" | tail -n +2)
        others=$(echo "$needs" | grep -v '^[[:space:]]*\(/usr/lib/\|/System/Library/\)' || true)
        codesign --verify "$program"
        echo "$program: from macOS $(otool -l "$program" | awk '$1 == "minos" { print $2; exit }')"
    else
        needs=$(ldd "$program")
        # What every Linux with the GNU C library has.
        others=$(echo "$needs" | grep -v 'linux-vdso\|ld-linux\|lib\(c\|m\|gcc_s\|pthread\|dl\|rt\|stdc++\)\.so' || true)
        echo "$program: from $(grep -ao 'GLIBC_[0-9.]*' "$program" | sort -uV | tail -1)"
    fi
    [ -z "$others" ] || { echo "$program needs what others may lack: $others" >&2; exit 1; }
done
for file in README.md STABLE.md LICENSE licences-of-blood/LICENSE; do [ -s "$file" ]; done
./moroi restore "$fixtures/damaged.wav" ../restored.flac --preset vinyl
./moroi analyze ../restored.flac
echo "ok  the archive works on $(uname -sm)"
