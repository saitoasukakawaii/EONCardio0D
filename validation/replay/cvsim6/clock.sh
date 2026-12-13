#!/usr/bin/env bash
set -euo pipefail
# Run after run.sh. Supply an EON static library and its dependencies.
D=$(cd "$(dirname "$0")" && pwd)
B=$1/cvsim/devel/C/6_comp_backend
O=$2
shift 2
test "$(git -C "$B" rev-parse HEAD)" = 8ae91dd5e2626c3a08075fc719db1045a596757c
gcc -std=gnu11 -O2 -I"$B" "$D/clock.c" "$B/main/initial.c" \
    "$B"/sim/{estimate,reflex}.c -lm -o "$O/clock"
"$O/clock" > "$O/timing.csv"
g++ -std=c++17 -O3 -I"$D/../../../include" "$D/replay_clock.cpp" "$@" -o "$O/replay_clock"
"$O/replay_clock" "$O/cvsim6.yaml" < "$O/timing.csv" > "$O/cvsim6_clock.csv"
python3 "$D/compare.py" "$O" --clock
