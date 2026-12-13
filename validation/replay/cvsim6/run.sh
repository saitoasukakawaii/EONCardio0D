#!/usr/bin/env bash
set -euo pipefail
# Usage: bash run.sh /path/to/MIT-LCP-cvsim /path/to/eon-cardio0d out_directory
D=$(cd "$(dirname "$0")" && pwd)
pin=8ae91dd5e2626c3a08075fc719db1045a596757c
test "$(git -C "$1" rev-parse HEAD)" = "$pin" || { echo "Expected CVSim $pin" >&2; exit 1; }
B=$1/cvsim/devel/C/6_comp_backend
git -C "$1" diff --exit-code HEAD -- cvsim/devel/C/6_comp_backend
O=$3
mkdir -p "$O"
gcc -O2 -std=gnu11 -I"$B" "$D/reference.c" "$B/main/initial.c" \
    "$B"/sim/{equation,estimate,rkqc,reflex}.c -lm -o "$O/reference"
for mode in paced native; do
    "$O/reference" "$mode" "$O/$mode-inputs.csv" > "$O/$mode.csv"
done
cmp "$O/paced-inputs.csv" "$O/native-inputs.csv"
python3 "$D/model.py" "$O/paced-inputs.csv" > "$O/cvsim6.yaml"
"$2" "$O/cvsim6.yaml" --out "$O"
python3 "$D/compare.py" "$O"
