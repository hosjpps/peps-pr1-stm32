"""
Расчётная проверка программ ATmega32 для ПР5 (avr-gcc и модели ATmega32 на компьютере нет: программы не
компилировались и не запускались, измерений нет). Проверяется то, что можно получить расчётом и разбором
текста программ: значение OCR1A и период Timer1, таблица кодов PORTA, ожидаемая последовательность, изображение
на индикаторе (модель из firmware/indicator.py, в том числе при перестановке линий a и g), токи сегментов.

Запуск: python3 model_atmega32.py   Результаты: ../sim/atmega32_model.json, ../sim/atmega32_model.log
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../firmware"))
import indicator as ind  # noqa: E402

SIM = os.path.join(HERE, "..", "sim")
F_CPU = 8_000_000
T_SYM_MS = 450
SEQ = [3, 1, 4, 1]
UF = 2.0                      # прямое падение красного сегмента, В
PRESCALERS = [(8, "CS11"), (64, "CS11|CS10"), (256, "CS12"), (1024, "CS12|CS10")]


def text(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def main():
    out, ok = [], True

    def expect(msg, cond):
        nonlocal ok
        out.append(f"  [{'OK' if cond else 'FAIL'}] {msg}")
        ok &= bool(cond)

    res = {}
    # ---------------------------------------------------------------- Timer1, CTC
    out.append("=== Timer1 ATmega32, режим CTC, F_CPU = 8 МГц, T_симв = 450 мс ===")
    rows = []
    for n, bits in PRESCALERS:
        f_cnt = F_CPU / n
        ticks = T_SYM_MS / 1000 * f_cnt
        ocr = round(ticks) - 1
        fits = 0 < ocr <= 65535
        t_real = (ocr + 1) * n / F_CPU * 1000 if fits else None
        d = abs(t_real - T_SYM_MS) / T_SYM_MS * 100 if fits else None
        rows.append(dict(prescaler=n, bits=bits, f_cnt=f_cnt, ticks=ticks, ocr=ocr if fits else None, t_ms=t_real, delta_pct=d))
        out.append(f"  N = {n:4d}: fсч = {f_cnt:9.1f} Гц, нужно {ticks:10.3f} отсчётов, "
                   + (f"OCR1A = {ocr}, T = {t_real:.4f} мс, δ = {d:.5f} %" if fits else "не помещается в 16 бит"))
    res["timer"] = rows
    chosen = next(r for r in rows if r["prescaler"] == 64)
    seq_c = text("sequence.c")
    m = re.search(r"#define\s+TIMER1_OCR_450MS\s+(\d+)U", seq_c)
    expect("OCR1A для N = 64: 450 мс * 125 000 Гц - 1 = 56249, помещается в 16 бит, период точно 450 мс",
           chosen["ocr"] == 56249 and abs(chosen["t_ms"] - 450) < 1e-9)
    expect("значение OCR1A в sequence.c совпадает с расчётным", m and int(m.group(1)) == chosen["ocr"])
    expect("N = 8 не подходит (нужно 450 000 отсчётов > 65 536); N = 256 и N = 1024 дают нецелое число отсчётов (ошибка > 0)",
           rows[0]["ocr"] is None and rows[2]["delta_pct"] > 0 and rows[3]["delta_pct"] > 0)
    expect("в sequence.c: режим CTC (WGM12), предделитель 64 (CS11 | CS10), прерывание OCIE1A, обработчик TIMER1_COMPA_vect",
           all(s in seq_c for s in ("(1U << WGM12)", "(1U << CS11) | (1U << CS10)", "(1U << OCIE1A)", "ISR(TIMER1_COMPA_vect)")))
    expect("в sequence.c: последовательность {3, 1, 4, 1}, DDRA = 0xFF, флаг display_event ставится только в ISR",
           "sequence[4] = {3U, 1U, 4U, 1U}" in seq_c and "DDRA = 0xFFU" in seq_c
           and seq_c.count("display_event = 1U") == 1)
    res["period_ms"] = chosen["t_ms"]

    # ---------------------------------------------------------------- таблица кодов PORTA
    out.append("=== Таблица кодов PORTA (по тексту программ) ===")
    for fn in ("static_digit.c", "sequence.c"):
        t = text(fn)
        tab = [int(x, 16) for x in re.search(r"segment_code_cc\[10\] = \{(.*?)\};", t, re.S).group(1).replace("U", "").replace("\n", " ").replace(",", " ").split()]
        expect(f"{fn}: таблица из 10 байт совпадает с таблицей 9.21", tab == ind.CODES)
    portA = {d: ind.CODES[d] for d in range(10)}
    for d in range(10):
        out.append(f"  цифра {d}: PORTA = 0x{portA[d]:02X}, сегменты {ind.name(ind.lit(portA[d]))}, на индикаторе читается {ind.recognized(ind.lit(portA[d]))}")
    expect("для всех цифр PORTA = таблица 9.21, изображение читается как заданная цифра",
           all(ind.recognized(ind.lit(portA[d])) == d for d in range(10)))
    res["porta"] = {str(d): portA[d] for d in range(10)}

    # ---------------------------------------------------------------- последовательность и диагностика
    out.append("=== Последовательный вывод 3-1-4-1 и диагностика a<->g (расчёт) ===")
    codes = [ind.CODES[SEQ[i % 4]] for i in range(8)]
    res["seq_codes"] = codes
    res["seq_times_ms"] = [chosen["t_ms"] * (k + 1) for k in range(8)]
    out.append("  ожидаемые PORTA после каждого события: " + ", ".join(f"0x{c:02X}" for c in codes))
    expect("расчётные моменты смены кода: 450, 900, ... мс (идеальная модель: задержка входа в прерывание и время "
           "выполнения команд не учитываются)", all(abs(t - 450 * (k + 1)) < 1e-9 for k, t in enumerate(res["seq_times_ms"])))
    diag = []
    for d in SEQ:
        bad = ind.lit(ind.CODES[d], ind.SWAP_AG)
        diag.append(dict(digit=d, bad=sorted(bad), shown=ind.recognized(bad)))
        out.append(f"  цифра {d}: при a<->g включены {ind.name(bad)} -> " + (f"читается как {ind.recognized(bad)}" if ind.recognized(bad) is not None else "не цифра"))
    expect("при a<->g цифры 3 и 1 выглядят правильно, цифра 4 искажается (a, b, c, f - не цифра); код PORTA не меняется",
           [x["shown"] for x in diag] == [3, 1, None, 1])
    res["diag"] = diag

    # ---------------------------------------------------------------- токи
    out.append("=== Токи сегментов (расчёт, U_F = 2,0 В, без учёта падения напряжения в выходном каскаде) ===")
    cur = {}
    for name, vcc, r, lim_pin, lim_tot in (("STM32F103C8", 3.3, 330, 25, 150), ("ATmega32", 5.0, 470, 40, 200)):
        i = (vcc - UF) / r * 1000
        cur[name] = dict(vcc=vcc, r=r, i_seg=i, i_8=7 * i, i_all8=8 * i, lim_pin=lim_pin, lim_tot=lim_tot)
        out.append(f"  {name}: I_сег = ({vcc} - {UF}) / {r} = {i:.2f} мА; цифра 8 (7 сегментов) {7 * i:.1f} мА; "
                   f"предел вывода {lim_pin} мА, суммарный {lim_tot} мА")
    expect("STM32F103C8: 3,94 мА на сегмент, 27,6 мА для цифры 8, не более 25 мА на вывод и 150 мА суммарно",
           abs(cur["STM32F103C8"]["i_seg"] - 3.939) < 0.01 and cur["STM32F103C8"]["i_seg"] < 25 and cur["STM32F103C8"]["i_all8"] < 150)
    expect("ATmega32: 6,38 мА на сегмент, 44,7 мА для цифры 8, не более 40 мА на вывод и 200 мА суммарно",
           abs(cur["ATmega32"]["i_seg"] - 6.383) < 0.01 and cur["ATmega32"]["i_seg"] < 40 and cur["ATmega32"]["i_all8"] < 200)
    res["currents"] = cur
    out.append("ИТОГ: " + ("все расчётные проверки пройдены (программа ATmega32 не компилировалась и не запускалась)" if ok else "ЕСТЬ ОШИБКИ"))

    s = "\n".join(out)
    print(s)
    with open(os.path.join(SIM, "atmega32_model.log"), "w", encoding="utf-8") as f:
        f.write(s + "\n")
    with open(os.path.join(SIM, "atmega32_model.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
