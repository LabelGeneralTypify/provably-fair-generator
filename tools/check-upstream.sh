#!/bin/sh
# Clone the three verifier repositories into a temporary folder and run
# tests/test_upstream_live.py against them. Needs git, Node 22.18+ and pytest.
set -eu
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
for repo in provably-fair-verifier provably-fair-algorithm crash-game; do
  git clone -q --depth 1 "https://github.com/LabelGeneralTypify/$repo.git" "$dir/$repo"
  printf '%-24s %s\n' "$repo" "$(git -C "$dir/$repo" rev-parse --short HEAD)"
done
PFGEN_UPSTREAM="$dir" python3 -m pytest -v tests/test_upstream_live.py "$@"
