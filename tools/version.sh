#!/bin/sh
# Prints the version of moroi, and fails unless every package and program has it.
set -eu
cd "$(dirname "$0")/.."

all=$(sed -n 's/^    version: "\(.*\)"$/\1/p' moroi*/package.blood tools/decode/package.blood
    sed -n 's/^@cli\.Command(name: "moroi[a-z-]*", version: "\(.*\)")$/\1/p' moroi-cli/main.blood moroi-server/main.blood moroi-tui/main.blood
    sed -n 's/^pub const VERSION: str = "\(.*\)"$/\1/p' moroi-cli/main.blood)
want=$(($(ls moroi*/package.blood | wc -l) + 5))
if [ "$(echo "$all" | wc -l)" -ne "$want" ] || [ "$(echo "$all" | sort -u | wc -l)" -ne 1 ]; then
    echo "the versions differ, or one is missing:" >&2
    grep -n 'version: "\|VERSION: str' moroi*/package.blood tools/decode/package.blood moroi-cli/main.blood moroi-server/main.blood moroi-tui/main.blood >&2
    exit 1
fi
echo "$all" | head -1
