#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p build
python3 upstream/tools/gen_engine_tables.py build/fe_tables.h
${CC:-cc} -O2 -std=c99 -fno-strict-aliasing -Wall -Wextra -Wno-unused-function -Wno-unused-parameter -Ibuild -o build/instrument native.c donors/sample/k_wav.c donors/sample/k_sf2.c donors/sample/k_slice.c -lm
if [ "${1:-}" = "--san" ]; then
 ${CC:-cc} -O1 -g -std=c99 -fno-strict-aliasing -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer -Ibuild -o build/instrument_san native.c donors/sample/k_wav.c donors/sample/k_sf2.c donors/sample/k_slice.c -lm
fi
python3 donors/pendel/gen_tables.py build/pd_tables.h --fs 44100
python3 studio.py header build/studio_spec.h
EBU="donors/ebur128/ebur128.c donors/ebur128/ebur128/once.simple.c"
PD="donors/pendel/pd_core.c donors/pendel/pd_osc.c donors/pendel/pd_modules.c donors/pendel/pd_effects.c"
${CC:-cc} -O2 -std=c99 -fno-strict-aliasing -Ibuild -Idonors/ebur128 -o build/fx fx.c $PD $EBU -lm
if [ "${1:-}" = "--san" ]; then
 ${CC:-cc} -O1 -g -std=c99 -fno-strict-aliasing -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer -Ibuild -Idonors/ebur128 -o build/fx_san fx.c $PD $EBU -lm
fi
