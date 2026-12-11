"""Схема ПР7 (рис. 9.32): измерение напряжения потенциометра встроенным АЦП STM32F103C8.
Запуск: python3 draw.py -> pr7_stm32.png/pdf; список цепей сверяется с ожидаемым."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../tools"))
import schem  # noqa: E402

G = schem.GREEN
V = "+3V3"


def sheet():
    s = schem.Sheet(150, 122, title="Измерение напряжения АЦП STM32F103C8T6\nСхема электрическая принципиальная",
                    code="ПР7.ПЭПС.010 Э3", author="Васин С.А.", group="ЭФБО-17-24")
    ax = s.ax
    wire = lambda *p: ax.plot([q[0] for q in p], [q[1] for q in p], color=G, lw=0.6)  # noqa: E731
    dot = lambda x, y: ax.plot([x], [y], "o", color=G, ms=2.2)  # noqa: E731
    s.ic("DD1", "STM32F103C8T6 (LQFP48)", 14, 20, 30,
         left=[(7, "NRST", V), (44, "BOOT0", "GND")],
         right=[(13, "PA3/ADC3", "AIN"), (14, "PA4/ADC4", "AIN"), (30, "PA9/TX", "TXD1")],
         top=[(1, "VBAT", f"~{V}"), (9, "VDDA", f"~{V}"), (24, "VDD", V), (36, "VDD", f"~{V}"), (48, "VDD", f"~{V}")],
         bottom=[(23, "VSS", "~GND"), (35, "VSS", "GND"), (47, "VSS", "~GND"), (8, "VSSA", "~GND")], pad=12)
    xs_top = [14 + 30 * (i + 1) / 6 for i in range(5)]
    wire((xs_top[0], 16), (xs_top[-1], 16))
    for x in xs_top[1:-1]:
        dot(x, 16)
    y_b = 20 + (2 * 3.6 + 24) + 4
    xs_bot = [14 + 30 * (i + 1) / 5 for i in range(4)]
    wire((xs_bot[0], y_b), (xs_bot[-1], y_b))
    for x in xs_bot[1:-1]:
        dot(x, y_b)
    s.text(14, 69, "Показаны используемые выводы DD1", size=5, style="italic")
    # потенциометр 10 кОм между VREF (+3V3 = VDDA) и GND, ползунок - цепь AIN
    s.ic("RV1", "POT-HG 10 кОм", 82, 24, 16, left=[(2, "W", "AIN")], top=[(1, "A", V)], bottom=[(3, "B", "GND")], pad=6)
    s.ic("C1", "100 нФ (VDDA)", 118, 24, 6, left=[(1, "", V)], right=[(2, "", "GND")], pad=4)
    s.ic("PV1", "DC Voltmeter", 82, 60, 16, left=[(1, "+", "AIN"), (2, "−", "GND")])
    s.ic("VT1", "Virtual Terminal", 118, 60, 18, left=[(1, "RXD", "TXD1"), (2, "TXD", ""), (3, "RTS", ""), (4, "CTS", "")])
    notes = ["VREF = VDDA = 3,3 В; RV1 между VREF и GND.", "Общая часть: ADC_CHANNEL = 3 (PA3),",
             "вариант 5: ADC_CHANNEL = 4 (PA4).", "VT1: 9600 бод, 8N1.", "Program File: build/PR7_ch4_poll.hex."]
    for i, line in enumerate(notes):
        s.text(10, 75 + 4.2 * i, line, size=5.2)
    exp = {
        V: {"DD1/7", "DD1/1", "DD1/9", "DD1/24", "DD1/36", "DD1/48", "RV1/1", "C1/1"},
        "GND": {"DD1/44", "DD1/23", "DD1/35", "DD1/47", "DD1/8", "RV1/3", "C1/2", "PV1/2"},
        "AIN": {"DD1/13", "DD1/14", "RV1/2", "PV1/1"},
        "TXD1": {"DD1/30", "VT1/1"},
    }
    ok = s.check_nets(exp)
    s.save(os.path.join(HERE, "pr7_stm32.png"), os.path.join(HERE, "pr7_stm32.pdf"))
    return ok


sys.exit(0 if sheet() else 1)
