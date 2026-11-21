"""Схемы ПР № 5: семисегментный индикатор с общим катодом (HG1), сегменты a-g, dp на PA0-PA7 через резисторы R1-R8,
Logic Analyzer LA1 на линиях PA0-PA7 (до резисторов). Рисунок 1 - STM32F103C8 (3,3 В, 330 Ом),
рисунок 2 - ATmega32 (5 В, 470 Ом, VCC и AVCC). Запуск: python3 draw.py -> pr5_stm32.png/pdf, pr5_atmega32.png/pdf,
проверка списка цепей."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../tools"))
import schem  # noqa: E402

SEG = ["a", "b", "c", "d", "e", "f", "g", "dp"]
IC_X, IC_Y, IC_W = 28, 22, 30
R_X, HG_X, HG_W = 74, 106, 34


def sheet(title, code, mcu_ref, mcu_value, left, top, bottom, pa_pins, rv, vcc, note_lines, extra=None):
    schem.PITCH = 7.0
    s = schem.Sheet(170, 180, title=title, code=code, author="Васин С.А.", group="ЭФБО-17-24")
    ax, G = s.ax, schem.GREEN
    wire = lambda *p: ax.plot([q[0] for q in p], [q[1] for q in p], color=G, lw=0.6)  # noqa: E731
    dot = lambda x, y: ax.plot([x], [y], "o", color=G, ms=2.2)  # noqa: E731

    s.ic(mcu_ref, mcu_value, IC_X, IC_Y, IC_W, left=left,
         right=[(p, f"PA{i}", f"~PA{i}") for i, p in enumerate(pa_pins)], top=top, bottom=bottom, pad=8)
    s.ic("HG1", "", HG_X, IC_Y, HG_W, left=[(i + 1, SEG[i], f"~SEG_{SEG[i].upper()}") for i in range(8)],
         bottom=[(9, "K", "GND")], pad=8)
    for i in range(8):
        y = IC_Y + 8 + 7 * i
        s.part(f"R{i + 1}", "R", R_X, y, "", (f"~PA{i}", f"~SEG_{SEG[i].upper()}"), orient="h")
        wire((IC_X + IC_W + 4, y), (R_X, y))
        wire((R_X + 20, y), (HG_X - 4, y))
    s.text(R_X, IC_Y - 1.5, f"R1–R8: {rv}", size=6)
    s.text(HG_X, IC_Y + 65 + 12, "HG1: семисегментный индикатор,\nобщий катод", size=6, va="top")

    h_ic = (8 - 1) * 7 + 16
    for lst, yb in ((top, IC_Y - 4), (bottom, IC_Y + h_ic + 4)):
        xs = [IC_X + IC_W * (i + 1) / (len(lst) + 1) for i in range(len(lst))]
        wire((xs[0], yb), (xs[-1], yb))
        for x in xs[1:-1]:
            dot(x, yb)

    # Logic Analyzer: каналы A-H подключены к PA0-PA7 одноимёнными метками цепей
    schem.PITCH = 4.6
    s.ic("LA1", "Logic Analyzer", IC_X, 120, 30, left=[(i + 1, "ABCDEFGH"[i], f"PA{i}") for i in range(8)], pad=5)
    schem.PITCH = 7.0
    for k, line in enumerate(note_lines):
        s.text(12, 103 + 4.2 * k, line, size=4.8)
    if extra:
        extra(s, wire, dot)
    return s


# ---------------------------------------------------------------- STM32F103C8T6 (LQFP48)
s1 = sheet("Подключение семисегментного индикатора к STM32F103C8\nСхема электрическая принципиальная", "ПР5.ПЭПС.001 Э3",
           "DD1", "STM32F103C8T6 (LQFP48)",
           left=[(7, "NRST", "+3V3"), (44, "BOOT0", "GND")],
           top=[(1, "VBAT", "~+3V3"), (9, "VDDA", "~+3V3"), (24, "VDD", "+3V3"), (36, "VDD", "~+3V3"), (48, "VDD", "~+3V3")],
           bottom=[(23, "VSS", "~GND"), (35, "VSS", "GND"), (47, "VSS", "~GND"), (8, "VSSA", "~GND")],
           pa_pins=[10, 11, 12, 13, 14, 15, 16, 17], rv="330 Ом", vcc="+3V3",
           note_lines=["Питание 3,3 В. Показаны используемые выводы DD1. Каналы A–H анализатора LA1",
                       "соединены с PA0–PA7 одноимёнными метками цепей (до резисторов R1–R8)."])
ok1 = s1.check_nets({
    **{f"PA{i}": {f"DD1/{10 + i}", f"R{i + 1}/1", f"LA1/{i + 1}"} for i in range(8)},
    **{f"SEG_{n.upper()}": {f"R{i + 1}/2", f"HG1/{i + 1}"} for i, n in enumerate(SEG)},
    "+3V3": {"DD1/7", "DD1/1", "DD1/9", "DD1/24", "DD1/36", "DD1/48"},
    "GND": {"DD1/44", "DD1/23", "DD1/35", "DD1/47", "DD1/8", "HG1/9"},
})
s1.save(os.path.join(HERE, "pr5_stm32.png"), os.path.join(HERE, "pr5_stm32.pdf"))


# ---------------------------------------------------------------- ATmega32 (DIP-40)
def r9(s, wire, dot):
    y_p = IC_Y + 8
    wire((14, y_p), (IC_X - 4, y_p))
    s.part("R9", "R", 14, y_p - 20, "10 кОм", ("+5V", "~RESET"), orient="v", lab="r")


s2 = sheet("Подключение семисегментного индикатора к ATmega32\nСхема электрическая принципиальная", "ПР5.ПЭПС.002 Э3",
           "DD1", "ATmega32 (DIP-40)",
           left=[(9, "RESET", "~RESET")],
           top=[(10, "VCC", "+5V"), (30, "AVCC", "~+5V")],
           bottom=[(11, "GND", "GND"), (31, "GND", "~GND")],
           pa_pins=[40, 39, 38, 37, 36, 35, 34, 33], rv="470 Ом", vcc="+5V",
           note_lines=["Питание 5 В: VCC и AVCC (AVCC питает порт A). Частота 8 МГц задаётся свойством",
                       "модели (внутренний RC-генератор); показаны используемые выводы DD1. Каналы A–H",
                       "анализатора LA1 соединены с PA0–PA7 метками цепей (до резисторов R1–R8)."],
           extra=r9)
ok2 = s2.check_nets({
    **{f"PA{i}": {f"DD1/{40 - i}", f"R{i + 1}/1", f"LA1/{i + 1}"} for i in range(8)},
    **{f"SEG_{n.upper()}": {f"R{i + 1}/2", f"HG1/{i + 1}"} for i, n in enumerate(SEG)},
    "RESET": {"DD1/9", "R9/2"},
    "+5V": {"DD1/10", "DD1/30", "R9/1"},
    "GND": {"DD1/11", "DD1/31", "HG1/9"},
})
s2.save(os.path.join(HERE, "pr5_atmega32.png"), os.path.join(HERE, "pr5_atmega32.pdf"))
print("ИТОГ:", "все цепи совпали" if ok1 and ok2 else "ЕСТЬ РАСХОЖДЕНИЯ")
sys.exit(0 if ok1 and ok2 else 1)
