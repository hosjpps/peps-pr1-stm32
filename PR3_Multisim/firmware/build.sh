#!/bin/sh
# Сборка программы ПР3 компилятором SDCC (модель small, МК-51). Запуск: sh build.sh
cd "$(dirname "$0")" || exit 1
mkdir -p build
sdcc -mmcs51 --model-small -Isrc --std-sdcc11 -o build/led_timer.ihx src/led_timer.c || exit 1
# вариант с поправкой на накладные расходы 21 мкс на квант (раздел 5.2 отчёта)
sdcc -mmcs51 --model-small -Isrc --std-sdcc11 -DCOMP_US=21 -o build/led_timer_comp.ihx src/led_timer.c || exit 1
rm -f build/*.asm build/*.lk build/*.mem build/*.rel build/*.rst build/*.sym build/*.cdb build/*.omf build/*.adb
for f in build/*.ihx; do cp "$f" "${f%.ihx}.hex"; done   # то же с расширением .hex (Intel HEX) для Multisim
ls -l build
