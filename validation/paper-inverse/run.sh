#!/usr/bin/env bash
set -euo pipefail
opt=${1:?specify EONOpt checkout}
out=${2:?specify new output directory}
test "$(git -C "$opt" rev-parse HEAD)" = cad3900fa161e78d46e95d7e233c1cfa7fb87fab
git -C "$opt" diff --exit-code HEAD -- include/eonopt/core.hpp src/core.cpp
test ! -e "$out"
d=validation/paper-inverse
build=build/paper-inverse
make -j4 BUILD="$build" "$build/libeoncardio0d.a"
cxx=${CXX:-g++}
"$cxx" -O3 -std=c++17 -Wall -Wextra -Iinclude -I"$opt/include" \
  "$d/fit.cpp" "$opt/src/core.cpp" "$build/libeoncardio0d.a" \
  -lyaml-cpp -ljsoncpp -o "$build/fit"
"$cxx" -O3 -std=c++17 -Iinclude validation/pulsatile-wk/native.cpp \
  "$build/libeoncardio0d.a" -lyaml-cpp -ljsoncpp -o "$build/wk"
"$build/fit" "$out"
python3 -B "$d/verify.py" "$out" --wk "$build/wk"
