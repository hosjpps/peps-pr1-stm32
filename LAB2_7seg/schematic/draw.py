"""Схема ЛР № 2: STM32F100RBT6 (LQFP64), 4-разрядный семисегментный индикатор с общим катодом.
Сегменты a–g, dp — PA0–PA7 через резисторы 330 Ом, катоды разрядов — PC0–PC3, вход PB0 — кнопка S1 с подтяжкой.
Запуск: python3 draw.py -> lab2_7seg.png/pdf, проверка списка цепей."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../tools"))
import schem  # noqa: E402

schem.PITCH = 7.0     # шаг выводов 7 мм: между резисторами остаётся место для подписей
s = schem.Sheet(170, 160, title="Подключение 4-разрядного семисегментного индикатора к STM32F100RBT6\nСхема электрическая принципиальная",
                code="ЛР2.ПЭПС.001 Э3", author="Васин С.А.", group="ЭФБО-17-24")
ax, G = s.ax, schem.GREEN
wire = lambda *p: ax.plot([q[0] for q in p], [q[1] for q in p], color=G, lw=0.6)  # noqa: E731
dot = lambda x, y: ax.plot([x], [y], "o", color=G, ms=2.2)  # noqa: E731

SEG = "abcdefg"
PA_PINS = [14, 15, 16, 17, 20, 21, 22, 23]          # PA0–PA7, LQFP64
PC_PINS = [8, 9, 10, 11]                            # PC0–PC3, LQFP64
IC_X, IC_Y, IC_W = 42, 18, 32

s.ic("DD1", "STM32F100RBT6 (LQFP64)", IC_X, IC_Y, IC_W,
     left=[(7, "NRST", "+3V3"), (26, "PB0", "~PB0"), (60, "BOOT0", "GND")],
     right=[(p, f"PA{i}", f"~PA{i}") for i, p in enumerate(PA_PINS)] + [(p, f"PC{i}", f"PC{i}") for i, p in enumerate(PC_PINS)],
     top=[(1, "VBAT", "~+3V3"), (13, "VDDA", "~+3V3"), (19, "VDD", "~+3V3"), (32, "VDD", "+3V3"),
          (48, "VDD", "~+3V3"), (64, "VDD", "~+3V3")],
     bottom=[(12, "VSSA", "~GND"), (18, "VSS", "~GND"), (31, "VSS", "GND"), (47, "VSS", "~GND"), (63, "VSS", "~GND")],
     pad=8)

HG_X = 112
SEG_NAMES = [f"{c}" for c in SEG] + ["dp"]
s.ic("HG1", "", HG_X, IC_Y, 36,
     left=[(i + 1, SEG_NAMES[i], f"~SEG_{SEG_NAMES[i].upper()}") for i in range(8)],
     bottom=[(9 + i, f"K{i + 1}", f"PC{i}") for i in range(4)], pad=8)

# PA0–PA7 -> R1–R8 (330 Ом) -> сегменты
row_y = [IC_Y + 8 + 7 * i for i in range(8)]
for i, y in enumerate(row_y):
    s.part(f"R{i + 1}", "R", 84, y, "", (f"~PA{i}", f"~SEG_{SEG_NAMES[i].upper()}"), orient="h")
    wire((IC_X + IC_W + 4, y), (84, y))
    wire((104, y), (HG_X - 4, y))

# PB0: R9 (подтяжка к +3V3) и кнопка S1 (замыкает на GND), активный уровень — «0»
X_SW, Y_PB0 = 22, IC_Y + 8 + 7
wire((IC_X - 4, Y_PB0), (X_SW, Y_PB0))
dot(X_SW, Y_PB0)
s.part("R9", "R", X_SW, Y_PB0 - 20, "10 кОм", ("+3V3", "~PB0"), orient="v", lab="r")
s.part("S1", "SW", X_SW, Y_PB0, "", ("~PB0", "GND"), orient="v", lab="r")
ax.plot([X_SW, X_SW + 3.2], [Y_PB0 + 7, Y_PB0 + 11.5], color=schem.COLOR, lw=0.7)      # подвижный контакт
ax.plot([X_SW - 1.5, X_SW + 1.5], [Y_PB0 + 13] * 2, color=schem.COLOR, lw=0.7)         # неподвижный контакт
s.text(X_SW + 3, Y_PB0 - 3.5, "PB0", size=6)
s.text(X_SW + 5.5, Y_PB0 + 16, "S1 — кнопка\nили генератор\nлог. уровней", size=5, va="top")
s.text(HG_X, IC_Y + 65 + 21, "HG1: 4-разрядный индикатор, общий катод", size=6)
s.text(84, IC_Y - 1.5, "R1–R8: 330 Ом", size=6)

# шины питания и земли микросхемы
xs_top = [IC_X + IC_W * (i + 1) / 7 for i in range(6)]
wire((xs_top[0], IC_Y - 4), (xs_top[-1], IC_Y - 4))
for x in xs_top[1:-1]:
    dot(x, IC_Y - 4)
h_ic = (12 - 1) * 7 + 16
xs_bot = [IC_X + IC_W * (i + 1) / 6 for i in range(5)]
wire((xs_bot[0], IC_Y + h_ic + 4), (xs_bot[-1], IC_Y + h_ic + 4))
for x in xs_bot[1:-1]:
    dot(x, IC_Y + h_ic + 4)

s.text(12, 124, "Питание 3,3 В. Выводы PC0–PC3 соединены с катодами K1–K4 одноимёнными цепями; нумерация выводов HG1 условная.",
       size=4.8)
s.text(12, 128.5, "Показаны используемые выводы DD1; блокировочные конденсаторы и цепь сброса стенда не показаны.", size=4.8)

ok = s.check_nets({
    **{f"PA{i}": {f"DD1/{PA_PINS[i]}", f"R{i + 1}/1"} for i in range(8)},
    **{f"SEG_{n.upper()}": {f"R{i + 1}/2", f"HG1/{i + 1}"} for i, n in enumerate(SEG_NAMES)},
    **{f"PC{i}": {f"DD1/{PC_PINS[i]}", f"HG1/{9 + i}"} for i in range(4)},
    "PB0": {"DD1/26", "R9/2", "S1/1"},
    "+3V3": {"DD1/7", "DD1/1", "DD1/13", "DD1/19", "DD1/32", "DD1/48", "DD1/64", "R9/1"},
    "GND": {"DD1/60", "DD1/12", "DD1/18", "DD1/31", "DD1/47", "DD1/63", "S1/2"},
})
s.save(os.path.join(HERE, "lab2_7seg.png"), os.path.join(HERE, "lab2_7seg.pdf"))
sys.exit(0 if ok else 1)
