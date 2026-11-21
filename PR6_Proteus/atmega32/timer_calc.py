"""Расчётная проверка таймера Timer1 для листинга 9.18 (ATmega32, 8 МГц, STEP_MS = 1 мс).
avr-gcc и модели ATmega32 на машине нет: программа не компилировалась и не запускалась, проверяются
только значения регистров, которые она записывает, по формулам и битовым позициям из описания ATmega32.
Запуск: python3 timer_calc.py  ->  ../sim/avr_calc.json, ../sim/avr_calc.log"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
F_CPU = 8_000_000
STEP_MS = 1
# позиции битов регистров ATmega32
WGM12, CS12, CS11, CS10, OCIE1A, OCF1A = 3, 2, 1, 0, 4, 4

out, ok = [], True


def expect(msg, cond):
    global ok
    out.append(f"  [{'OK' if cond else 'FAIL'}] {msg}")
    ok &= bool(cond)


tccr1b = (1 << WGM12) | (1 << CS11) | (1 << CS10)
cs = tccr1b & 7
prescaler = {1: 1, 2: 8, 3: 64, 4: 256, 5: 1024}[cs]
f_cnt = F_CPU / prescaler
counts = 125 * STEP_MS
ocr1a = counts - 1
t_step = (ocr1a + 1) / f_cnt
period = 256 * t_step
out.append(f"TCCR1B = (1<<WGM12)|(1<<CS11)|(1<<CS10) = 0x{tccr1b:02X}: CS12..0 = {cs:03b} -> clk/{prescaler}, "
           f"WGM13:0 = 0100 (CTC, TOP = OCR1A)")
out.append(f"fcnt = {F_CPU} / {prescaler} = {f_cnt:.0f} Гц; counts = 125·STEP_MS = {counts}; OCR1A = counts − 1 = {ocr1a}")
out.append(f"Tш = (OCR1A + 1) / fcnt = {t_step * 1000:.6f} мс; Tпилы = 256·Tш = {period * 1000:.6f} мс")
out.append(f"TIMSK |= (1<<OCIE1A) = 0x{1 << OCIE1A:02X}; TIFR |= (1<<OCF1A) = 0x{1 << OCF1A:02X} (запись 1 сбрасывает флаг)")
expect("предделитель 64 при 8 МГц даёт 125 кГц", prescaler == 64 and f_cnt == 125_000)
expect("OCR1A = 124 при STEP_MS = 1 (125·1 − 1)", ocr1a == 124)
expect("Tш = 1,000 мс, Tпилы = 256,000 мс", abs(t_step - 1e-3) < 1e-12 and abs(period - 0.256) < 1e-12)
expect("OCR1A помещается в 16 разрядов при STEP_MS ≤ 524 (125·524 − 1 = 65499)", 125 * 524 - 1 <= 0xFFFF < 125 * 525 - 1 + 1)
periods = [period * 1000] * 5
res = dict(tccr1b=tccr1b, prescaler=prescaler, f_cnt=f_cnt, ocr1a=ocr1a, t_step_ms=t_step * 1000,
           period_ms=period * 1000, periods_ms=periods)
out.append("ИТОГ: " + ("все проверки пройдены" if ok else "ЕСТЬ ОШИБКИ"))
print("\n".join(out))
os.makedirs(SIM, exist_ok=True)
with open(os.path.join(SIM, "avr_calc.log"), "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
with open(os.path.join(SIM, "avr_calc.json"), "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False)
raise SystemExit(0 if ok else 1)
