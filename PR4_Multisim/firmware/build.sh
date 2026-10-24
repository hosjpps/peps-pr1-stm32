#!/bin/sh
# Сборка программы ПР4 компилятором SDCC (модель small, МК-51). Запуск: sh build.sh
cd "$(dirname "$0")" || exit 1
mkdir -p build
sdcc -mmcs51 --model-small -Isrc --std-sdcc11 -o build/serial_tx.ihx src/serial_tx.c || exit 1
sdcc -mmcs51 --model-small -Isrc --std-sdcc11 -o build/ti_probe.ihx src/ti_probe.c || exit 1
sdcc -mmcs51 --model-small -Isrc --std-sdcc11 -o build/ref_mode2.ihx src/ref_mode2.c || exit 1
rm -f build/*.asm build/*.lk build/*.mem build/*.rel build/*.rst build/*.sym build/*.cdb build/*.omf build/*.adb
for f in build/*.ihx; do cp "$f" "${f%.ihx}.hex"; done   # то же с расширением .hex (Intel HEX) для Multisim
ls -l build
