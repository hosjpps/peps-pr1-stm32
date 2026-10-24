"""Схема ПР1 (Proteus), индивидуальный вариант 5: SA1 (SW-SPDT) -> PA8, PA9 -> R1 -> HL1 -> GND.
Запуск: python3 draw.py -> pr1_gpio_io.png/pdf, проверка списка цепей."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../tools"))
import schem  # noqa: E402

s = schem.Sheet(190, 150, title="Устройство ввода-вывода (вариант 5: PA8 -> PA9)\nСхема электрическая принципиальная",
                code="ПР1.ПЭПС.001 Э3", author="Васин С.А.", group="ЭФБО-17-24")
ax, G = s.ax, schem.GREEN

s.ic("DD1", "STM32F103C8T6 (LQFP48)", 70, 42, 30,
     left=[(7, "NRST", "+3V3"), (44, "BOOT0", "GND"), (29, "PA8", "PA8")],
     right=[(30, "PA9", "~PA9")],
     top=[(1, "VBAT", "~+3V3"), (9, "VDDA", "~+3V3"), (24, "VDD", "+3V3"), (36, "VDD", "~+3V3"),
          (48, "VDD", "~+3V3")],
     bottom=[(23, "VSS", "~GND"), (35, "VSS", "GND"), (47, "VSS", "~GND"), (8, "VSSA", "~GND")], pad=12)
s.text(70, 92, "Показаны используемые выводы DD1", size=5, style="italic")
s.ic("SA1", "SW-SPDT", 14, 55.8, 22, right=[(2, "COM", "PA8")], top=[(1, "A", "+3V3")], bottom=[(3, "C", "GND")])

wire = lambda *p: ax.plot([q[0] for q in p], [q[1] for q in p], color=G, lw=0.6)  # noqa: E731
dot = lambda x, y: ax.plot([x], [y], "o", color=G, ms=2.2)  # noqa: E731
wire((104, 54), (118, 54))
s.part("R1", "R", 118, 54, "220 Ом", ("~PA9", "~LEDA"))
s.part("HL1", "LED", 118, 74, "LED-GREEN", ("~LEDA", "GND"))
s.text(106, 51.5, "PA9", size=6)
xs_top = [70 + 30 * (i + 1) / 6 for i in range(5)]
wire((xs_top[0], 38), (xs_top[-1], 38))
for x in xs_top[1:-1]:
    dot(x, 38)
xs_bot = [70 + 30 * (i + 1) / 5 for i in range(4)]
wire((xs_bot[0], 77.2), (xs_bot[-1], 77.2))
for x in xs_bot[1:-1]:
    dot(x, 77.2)
s.text(12, 118, "Питание 3,3 В. SA1 подаёт на PA8 логическую 1 (+3,3 В) или 0 (GND); светодиод включён "
       "с активным высоким уровнем на PA9.", size=5.2)

ok = s.check_nets({
    "PA8": {"DD1/29", "SA1/2"},
    "PA9": {"DD1/30", "R1/1"},
    "LEDA": {"R1/2", "HL1/1"},
    "+3V3": {"DD1/7", "DD1/1", "DD1/9", "DD1/24", "DD1/36", "DD1/48", "SA1/1"},
    "GND": {"DD1/44", "DD1/23", "DD1/35", "DD1/47", "DD1/8", "HL1/2", "SA1/3"},
})
s.save(os.path.join(HERE, "pr1_gpio_io.png"), os.path.join(HERE, "pr1_gpio_io.pdf"))
sys.exit(0 if ok else 1)
