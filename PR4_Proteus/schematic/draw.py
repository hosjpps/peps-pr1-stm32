"""Схема обмена STM32F103C8 с Virtual Terminal, Logic Analyzer и светодиодом PA1 (рис. 9.13 методички).
Запуск:  python3 draw.py  ->  pr4_usart.png / pr4_usart.pdf, проверка списка цепей."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../tools"))
import schem  # noqa: E402

s = schem.Sheet(160, 130, title="Обмен STM32F103C8 с Virtual Terminal по USART1\nСхема электрическая принципиальная",
                code="ПР4.ПЭПС.007 Э3", author="Васин С.А.", group="ЭФБО-17-24")
ax = s.ax
G = schem.GREEN

# ---- DD1: STM32F103C8T6 (показаны используемые выводы) ----
s.ic("DD1", "STM32F103C8T6 (LQFP48)", 24, 22, 34,
     left=[(7, "NRST", "+3V3"), (44, "BOOT0", "GND")],
     right=[(30, "PA9/USART1_TX", "~TX"), (31, "PA10/USART1_RX", "~RX"), (11, "PA1", "LED")],
     top=[(1, "VBAT", "~+3V3"), (9, "VDDA", "~+3V3"), (24, "VDD", "+3V3"), (36, "VDD", "~+3V3"),
          (48, "VDD", "~+3V3")],
     bottom=[(23, "VSS", "~GND"), (35, "VSS", "GND"), (47, "VSS", "~GND"), (8, "VSSA", "~GND")])
s.text(24, 58, "Показаны используемые выводы DD1", size=5, style="italic")

# ---- VT1: Virtual Terminal, LA1: Logic Analyzer ----
s.ic("VT1", "Virtual Terminal", 104, 22, 26,
     left=[(1, "RXD", "~TX"), (2, "TXD", "~RX")])
s.ic("LA1", "Logic Analyzer", 104, 50, 26,
     left=[(1, "A", "~TX")])
s.text(104, 15, "9600 / 38400 бод, 8N1", size=5, style="italic")
s.text(104, 43, "канал A - на линии PA9", size=5, style="italic")


def wire(*pts):
    ax.plot([p[0] for p in pts], [p[1] for p in pts], color=G, lw=0.6)


def dot(x, y):
    ax.plot([x], [y], "o", color=G, ms=2.2)


pin_y = lambda top, i: top + 5.4 + 3.6 * i  # noqa: E731
x_mcu, x_dev = 24 + 34 + 4, 104 - 4
y_tx, y_rx = pin_y(22, 0), pin_y(22, 1)
y_la = pin_y(50, 0)
XB = 98
wire((x_mcu, y_tx), (x_dev, y_tx))
wire((x_mcu, y_rx), (x_dev, y_rx))
dot(XB, y_tx)
wire((XB, y_tx), (XB, y_la), (x_dev, y_la))
s.text(72, y_tx - 1.6, "TX: PA9 → RXD", size=5.2)
s.text(72, y_rx + 3.6, "RX: PA10 ← TXD", size=5.2)
s.text(104, 70, "Вывод GND к VT1 и LA1 не подключается\n(как в методических указаниях).", size=5)

# ---- общие шины питания и земли DD1 (выводы объединены линией) ----
xs_top = [24 + 34 * (i + 1) / 6 for i in range(5)]
wire((xs_top[0], 18), (xs_top[-1], 18))
for x in xs_top[1:-1]:
    dot(x, 18)
xs_bot = [24 + 34 * (i + 1) / 5 for i in range(4)]
wire((xs_bot[0], 44), (xs_bot[-1], 44))
for x in xs_bot[1:-1]:
    dot(x, 44)

# ---- развязывающий конденсатор и светодиод результата PA1 ----
s.part("C1", "C", 44, 72, "0,1 мкФ", ("+3V3", "GND"))
s.part("R1", "R", 22, 74, "330 Ом", ("LED", "~LEDA"))
s.part("HL1", "LED", 22, 94, "LED-GREEN", ("~LEDA", "GND"))
s.text(10, 69, "светодиод (PA1)", size=5, style="italic")
s.text(60, 100, "Питание DD1 — 3,3 В; общий провод — GND.", size=5.5)
s.text(60, 88, "Диагностика варианта 5: вывод PA9 временно переводится в режим\nобычного GPIO программно, схема соединений не меняется.", size=5, style="italic")

expected = {
    "TX": {"DD1/30", "VT1/1", "LA1/1"},
    "RX": {"DD1/31", "VT1/2"},
    "+3V3": {"DD1/7", "DD1/1", "DD1/9", "DD1/24", "DD1/36", "DD1/48", "C1/1"},
    "GND": {"DD1/44", "DD1/23", "DD1/35", "DD1/47", "DD1/8", "C1/2", "HL1/2"},
    "LED": {"DD1/11", "R1/1"},
    "LEDA": {"R1/2", "HL1/1"},
}
ok = s.check_nets(expected)
s.save(os.path.join(HERE, "pr4_usart.png"), os.path.join(HERE, "pr4_usart.pdf"))
sys.exit(0 if ok else 1)
