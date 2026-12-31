#!/bin/sh
# Packs build/moroi, build/moroi-server and build/moroi-tui for a release, as they are:
# build/release/moroi-VERSION-SYSTEM.tar.gz and build/release/SHA256SUMS. SYSTEM is linux-x86-64, linux-arm64 or macos-arm64.
# On a Mac this needs GNU tar: brew install gnu-tar
set -eu
cd "$(dirname "$0")/.."

version=$(sh tools/version.sh)
for program in moroi moroi-server moroi-tui; do
    says=$("build/$program" --version)
    [ "$says" = "$version" ] || { echo "build/$program is version $says, not $version" >&2; exit 1; }
done

case "$(uname -sm)" in
    "Linux x86_64") system=linux-x86-64 ;;
    "Linux aarch64") system=linux-arm64 ;;
    "Darwin arm64") system=macos-arm64 ;;
    *) echo "there are no releases for $(uname -sm)" >&2; exit 1 ;;
esac
tar=tar
sum="sha256sum"
command -v gtar > /dev/null && tar=gtar
command -v sha256sum > /dev/null || sum="shasum -a 256"

name="moroi-$version-$system"
rm -rf build/release
mkdir -p "build/release/$name/licences-of-blood"
cp build/moroi build/moroi-server build/moroi-tui README.md STABLE.md LICENSE "build/release/$name/"
# The programs contain Blood's runtime.
blood="${BLOOD_HOME:-$HOME/.blood}/toolchains/v$(blood --version | cut -d' ' -f2)"
cp "$blood/LICENSE" "$blood/THIRD-PARTY-NOTICES.md" "$blood/UNICODE-LICENSE.txt" "build/release/$name/licences-of-blood/"

cd build/release
chmod -R u=rwX,go=rX "$name"
# The same programs always give the same file.
$tar --sort=name --mtime="@$(git log -1 --format=%ct)" --owner=0 --group=0 --numeric-owner -cf - "$name" | gzip -n > "$name.tar.gz"
rm -r "$name"
$sum "$name.tar.gz" > SHA256SUMS
cat SHA256SUMS
