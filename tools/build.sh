#!/usr/bin/env bash
# Rebuild all versions from panther_gltf/ into a separate folder (default: ./build).
set -euo pipefail
tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(dirname "$tools")
out=${1:-$repo/build}
py=${PYTHON:-python3}
mkdir -p "$out"
out=$(cd "$out" && pwd)
if [[ $out == "$repo" ]]; then
  echo "Choose an output folder other than the repository itself." >&2
  exit 1
fi
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

"$py" "$tools/repaint.py" "$repo/panther_gltf" "$out/panther_fixed_gltf" --fur "$work/fur.npy"
"$py" "$tools/open_gap.py" "$repo/panther_gltf" "$out/panther_fixed_gltf" "$work/fur.npy" "$out/panther_open_gltf"
"$py" "$tools/fix_base.py" "$repo/panther_gltf" "$out/panther_open_gltf" "$out/panther_complete_gltf"

"$py" "$tools/pack_glb.py" "$repo/panther_gltf" "$out/panther.glb"
"$py" "$tools/pack_glb.py" "$out/panther_fixed_gltf" "$out/panther_fixed.glb"
"$py" "$tools/pack_glb.py" "$out/panther_open_gltf" "$out/panther_open.glb"
"$py" "$tools/pack_glb.py" "$out/panther_complete_gltf" "$out/panther_complete.glb"

"$py" "$tools/build_viewer.py" "$out/panther.glb" "$out/viewer.html" --title "Panther scan"
"$py" "$tools/build_viewer.py" "$out/panther_fixed.glb" "$out/viewer_fixed.html" --title "Panther scan, repaired"
"$py" "$tools/build_viewer.py" "$out/panther_open.glb" "$out/viewer_open.html" --title "Panther scan, gap opened"
"$py" "$tools/build_viewer.py" "$out/panther_complete.glb" "$out/index.html" --title "Der Panther, Franz Marc, 1908"
