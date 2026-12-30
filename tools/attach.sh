#!/bin/sh
# Attaches the files of FOLDER to the release of TAG: attach.sh OWNER/REPO TAG FOLDER
# A file that is there already must be the same. It is never replaced, because someone may have downloaded it.
set -eu
repo=$1
tag=$2
folder=$3

there=$(gh api "repos/$repo/releases/tags/$tag" --jq '.assets[] | "\(.name) \(.digest)"')
# First look at all of them, so that nothing is added next to a different file.
for file in "$folder"/*; do
    name=$(basename "$file")
    digest="sha256:$(sha256sum "$file" | cut -d' ' -f1)"
    if echo "$there" | grep -qF "$name " && ! echo "$there" | grep -qxF "$name $digest"; then
        echo "::error::The release has a different $name. Delete it there and run this again, or keep it and ignore this."
        exit 1
    fi
done
for file in "$folder"/*; do
    if echo "$there" | grep -qF "$(basename "$file") "; then
        echo "$(basename "$file") is there already"
    else
        gh release upload "$tag" "$file" --repo "$repo"
    fi
done
