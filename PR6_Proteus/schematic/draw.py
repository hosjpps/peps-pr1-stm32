"""Схемы ПР6 (рис. 9.31): матрица R–2R к STM32F103C8 (PA0–PA7, 3,3 В) и к ATmega32 (PB0–PB7, 5 В).
Запуск: python3 draw.py -> pr6_stm32.png/pdf, pr6_atmega32.png/pdf; список цепей сверяется с ожидаемым."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../tools"))
import schem  # noqa: E402

G = schem.GREEN
X_RAIL, Y_OUT, DY = 90, 20, 20     # ось лестницы, y узла N7 (выход), шаг между узлами


def ladder(s):
    """Лестница R–2R: узлы N0…N7 (N7 = UOUT) на вертикальной оси; ветви D0…D7, завершающий 2R, приборы."""
    ax = s.ax
    wire = lambda *p: ax.plot([q[0] for q in p], [q[1] for q in p], color=G, lw=0.6)  # noqa: E731
    dot = lambda x, y: ax.plot([x], [y], "o", color=G, ms=2.2)  # noqa: E731
    node = lambda k: Y_OUT + (7 - k) * DY                                              # noqa: E731
    nn = lambda k: "UOUT" if k == 7 else f"N{k}"                                      # noqa: E731
    for k in range(1, 8):                                  # последовательные R между N(k-1) и Nk, сверху вниз
        s.part(f"R{k}", "R", X_RAIL, node(k), "10 кОм", (f"~{nn(k)}", f"~{nn(k - 1)}"), orient="v")
    for b in range(8):                                     # ветви 2R разрядов
        s.part(f"R{8 + b}", "R", X_RAIL - 20, node(b), "20 кОм", (f"D{b}", f"~{nn(b)}"), orient="h")
        dot(X_RAIL, node(b))
    s.part("R16", "R", X_RAIL, node(0), "20 кОм", ("~N0", "GND"), orient="v")   # завершающий 2R
    s.text(X_RAIL + 3, node(0) + 20 + 7, "завершающий 2R", size=5.2)
    # выход: вольтметр и осциллограф
    s.ic("PV1", "DC Voltmeter", 116, 14.6, 22, left=[(1, "+", "~UOUT"), (2, "−", "GND")])
    s.ic("OSC1", "Oscilloscope", 116, 42, 22, left=[(1, "A", "~UOUT"), (2, "B", ""), (3, "C", ""), (4, "D", "")])
    wire((X_RAIL, Y_OUT), (112, Y_OUT))
    dot(X_RAIL, Y_OUT)
    dot(104, Y_OUT)
    wire((104, Y_OUT), (104, 47.4), (112, 47.4))
    s.text(95, Y_OUT - 1.5, "UOUT", size=6)
    # логический анализатор — на линиях D0…D7 до резисторов
    s.ic("LA1", "Logic Analyzer", 116, 80, 22, left=[(b + 1, f"{b}", f"D{b}") for b in range(8)])
    s.text(116, 133, "D0…D7 — до резисторов", size=5.2)


def sheet(plat):
    if plat == "stm32":
        title, code, volt = "Матрица R–2R к порту A STM32F103C8T6\nСхема электрическая принципиальная", \
            "ПР6.ПЭПС.008 Э3", "+3V3"
    else:
        title, code, volt = "Матрица R–2R к порту B ATmega32\nСхема электрическая принципиальная", \
            "ПР6.ПЭПС.009 Э3", "+5V"
    s = schem.Sheet(160, 222, title=title, code=code, author="Васин С.А.", group="ЭФБО-17-24")
    ax = s.ax
    wire = lambda *p: ax.plot([q[0] for q in p], [q[1] for q in p], color=G, lw=0.6)  # noqa: E731
    dot = lambda x, y: ax.plot([x], [y], "o", color=G, ms=2.2)  # noqa: E731
    pins = {}
    if plat == "stm32":
        s.ic("DD1", "STM32F103C8T6 (LQFP48)", 14, 20, 30,
             left=[(7, "NRST", volt), (44, "BOOT0", "GND")],
             right=[(10 + b, f"PA{b}", f"D{b}") for b in range(8)],
             top=[(1, "VBAT", f"~{volt}"), (9, "VDDA", f"~{volt}"), (24, "VDD", volt), (36, "VDD", f"~{volt}"),
                  (48, "VDD", f"~{volt}")],
             bottom=[(23, "VSS", "~GND"), (35, "VSS", "GND"), (47, "VSS", "~GND"), (8, "VSSA", "~GND")], pad=12)
        vcc_pins = {"DD1/7", "DD1/1", "DD1/9", "DD1/24", "DD1/36", "DD1/48"}
        gnd_pins = {"DD1/44", "DD1/23", "DD1/35", "DD1/47", "DD1/8"}
        dd = {b: f"DD1/{10 + b}" for b in range(8)}
        n_top, n_bot = 5, 4
        s.text(14, 90, "Показаны используемые выводы DD1", size=5, style="italic")
        notes = ["Питание 3,3 В; порт PA0–PA7:", "D0–D7, PA0 — младший разряд; TIM2.", "Proteus: Program File =",
                 "build/PR6_ramp_1ms.elf (или .hex)."]
    else:
        s.ic("DD1", "ATmega32 (DIP-40)", 14, 20, 30,
             left=[(9, "RESET", volt)],
             right=[(1 + b, f"PB{b}", f"D{b}") for b in range(8)],
             top=[(10, "VCC", volt), (30, "AVCC", f"~{volt}")],
             bottom=[(11, "GND", "GND"), (31, "GND", "~GND")], pad=12)
        vcc_pins = {"DD1/9", "DD1/10", "DD1/30"}
        gnd_pins = {"DD1/11", "DD1/31"}
        dd = {b: f"DD1/{1 + b}" for b in range(8)}
        n_top, n_bot = 2, 2
        s.text(14, 90, "Показаны используемые выводы DD1", size=5, style="italic")
        notes = ["Питание 5 В; порт PB0–PB7:", "D0–D7, PB0 — младший разряд; Timer1.", "Proteus: Clock Frequency = 8 MHz,",
                 "Program File — .hex."]
    xs_top = [14 + 30 * (i + 1) / (n_top + 1) for i in range(n_top)]
    wire((xs_top[0], 16), (xs_top[-1], 16))
    for x in xs_top[1:-1]:
        dot(x, 16)
    y_b = 20 + (7 * 3.6 + 24) + 4
    xs_bot = [14 + 30 * (i + 1) / (n_bot + 1) for i in range(n_bot)]
    wire((xs_bot[0], y_b), (xs_bot[-1], y_b))
    for x in xs_bot[1:-1]:
        dot(x, y_b)
    ladder(s)
    notes += ["", "Выводы D0…D7 соединены по", "меткам цепей. R = 10 кОм,", "2R = 20 кОм, допуск одинаковый.", "",
              "UOUT — только на высокоомные", "входы вольтметра и осциллографа."]
    for i, line in enumerate(notes):
        s.text(10, 105 + 4.2 * i, line, size=5.2)

    exp = {f"D{b}": {dd[b], f"R{8 + b}/1", f"LA1/{b + 1}"} for b in range(8)}
    exp["UOUT"] = {"R7/1", "R15/2", "PV1/1", "OSC1/1"}
    for k in range(1, 7):
        exp[f"N{k}"] = {f"R{k}/1", f"R{k + 1}/2", f"R{8 + k}/2"}
    exp["N0"] = {"R1/2", "R8/2", "R16/1"}
    exp[volt] = vcc_pins
    exp["GND"] = gnd_pins | {"R16/2", "PV1/2"}
    ok = s.check_nets(exp)
    name = "pr6_stm32" if plat == "stm32" else "pr6_atmega32"
    s.save(os.path.join(HERE, name + ".png"), os.path.join(HERE, name + ".pdf"))
    return ok


ok = sheet("stm32")
ok = sheet("avr") and ok
sys.exit(0 if ok else 1)
