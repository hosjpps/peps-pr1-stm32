"""Схема наблюдения ШИМ (рис. 9.33): STM32F103C8, TIM2_CH2 на PA1, канал A Logic Analyzer и светодиод через 330 Ом.
Запуск: python3 draw.py -> pr8_pwm.png/pdf, проверка списка цепей."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../tools"))
import schem  # noqa: E402

s = schem.Sheet(160, 150, title="Наблюдение ШИМ TIM2_CH2 (PA1) STM32F103C8\nСхема электрическая принципиальная",
                code="ПР8.ПЭПС.010 Э3", author="Васин С.А.", group="ЭФБО-17-24")
ax, G = s.ax, schem.GREEN

s.ic("DD1", "STM32F103C8T6 (LQFP48)", 24, 42, 30,
     left=[(7, "NRST", "+3V3"), (44, "BOOT0", "GND")],
     right=[(11, "PA1", "~PWM")],
     top=[(1, "VBAT", "~+3V3"), (9, "VDDA", "~+3V3"), (24, "VDD", "+3V3"), (36, "VDD", "~+3V3"),
          (48, "VDD", "~+3V3")],
     bottom=[(23, "VSS", "~GND"), (35, "VSS", "GND"), (47, "VSS", "~GND"), (8, "VSSA", "~GND")], pad=12)
s.text(24, 90, "Показаны используемые выводы DD1", size=5, style="italic")
s.ic("LA1", "Logic Analyzer", 100, 48.6, 26, left=[(1, "A", "~PWM")], right=[(2, "B", ""), (3, "C", ""), (4, "D", "")])

wire = lambda *p: ax.plot([q[0] for q in p], [q[1] for q in p], color=G, lw=0.6)  # noqa: E731
dot = lambda x, y: ax.plot([x], [y], "o", color=G, ms=2.2)  # noqa: E731
wire((58, 54), (96, 54))
dot(76, 54)
s.part("R1", "R", 76, 54, "330 Ом", ("~PWM", "~LEDA"))
s.part("HL1", "LED", 76, 74, "LED-GREEN", ("~LEDA", "GND"))
xs_top = [24 + 30 * (i + 1) / 6 for i in range(5)]
wire((xs_top[0], 38), (xs_top[-1], 38))
for x in xs_top[1:-1]:
    dot(x, 38)
xs_bot = [24 + 30 * (i + 1) / 5 for i in range(4)]
wire((xs_bot[0], 73.6), (xs_bot[-1], 73.6))
for x in xs_bot[1:-1]:
    dot(x, 73.6)
s.text(60, 51.5, "PA1 / TIM2_CH2", size=6)
for i, line in enumerate(["Питание 3,3 В. PA1 — AF push-pull", "(CRL = 0x444444A4), выход TIM2_CH2.",
                          "Светодиод — только индикатор;", "измерения — по Logic Analyzer."]):
    s.text(24, 97 + 4.2 * i, line, size=5.2)

ok = s.check_nets({
    "PWM": {"DD1/11", "LA1/1", "R1/1"},
    "LEDA": {"R1/2", "HL1/1"},
    "+3V3": {"DD1/7", "DD1/1", "DD1/9", "DD1/24", "DD1/36", "DD1/48"},
    "GND": {"DD1/44", "DD1/23", "DD1/35", "DD1/47", "DD1/8", "HL1/2"},
})
s.save(os.path.join(HERE, "pr8_pwm.png"), os.path.join(HERE, "pr8_pwm.pdf"))
from PIL import Image  # noqa: E402
Image.open(os.path.join(HERE, "pr8_pwm.png")).crop((90, 300, 1400, 1180)).save(os.path.join(HERE, "pr8_pwm_crop.png"))
sys.exit(0 if ok else 1)
