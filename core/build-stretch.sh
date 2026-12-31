#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p build
${CXX:-c++} -std=c++17 -O2 -DNDEBUG -Idonors/signalsmith-linear/include -o build/stretch stretch10.cpp
