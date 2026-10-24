"""Принципиальная схема ПР3 (светодиод на P1.3 МК-51, амперметр и вольтметр) и проверка списка цепей.

Запуск: python3 draw.py  -> schematics/pr3.png|pdf (ПР3.ПЭПС.005 Э3).
Соединения заданы именами цепей (как метки цепей в Multisim). Список цепей, рассчитанный из тех же данных,
сверяется с ожидаемым (Sheet.check_nets); скрипт завершается с ошибкой при расхождении.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle  # noqa: E402
from schem import COLOR, GREEN, LINE, Sheet  # noqa: E402

plt.rcParams["font.family"] = ["Times New Roman", "DejaVu Serif"]
OUT = os.path.join(HERE, "schematics")


class PR3Sheet(Sheet):
    def meter(self, ref, letter, x, y, value, nets, lab="r"):
        """Измерительный прибор (вертикальный, как part): окружность с буквой A или V. Вывод 1 - «+» (сверху)."""
        a, L = self.ax, 7.0
        cy = y + L + 3
        a.plot([x, x], [y, y + L], color=GREEN, lw=LINE * 1.4)
        a.plot([x, x], [y + L + 6, y + 2 * L + 6], color=GREEN, lw=LINE * 1.4)
        a.add_patch(Circle((x, cy), 3.0, fill=True, fc="white", ec=COLOR, lw=0.7))
        a.text(x, cy + 0.1, letter, ha="center", va="center", fontsize=7.5, fontweight="bold")
        a.text(x + 1.4, y + L - 0.6, "+", fontsize=6, ha="left", va="bottom")
        a.text(x + 1.4, y + L + 6.6, "–", fontsize=6, ha="left", va="top")
        lx, ha = (x + 4.5, "left") if lab == "r" else (x - 4.5, "right")
        a.text(lx, cy - 1.2, ref, fontsize=6, va="center", ha=ha)
        a.text(lx, cy + 1.6, value, fontsize=5.5, va="center", ha=ha)
        self._label(nets[0], x, y, "t")
        self._label(nets[1], x, y + 2 * L + 6, "b")
        self.parts[ref] = {1: (letter, nets[0]), 2: (letter, nets[1])}

    def led_arrows(self, x, y):
        """Стрелки излучения у светодиода, нарисованного part(..., 'LED', x, y)."""
        cy = y + 7.0 + 3
        for dy in (0, 2.2):
            self.ax.annotate("", xy=(x + 6.2, cy - 3.2 + dy), xytext=(x + 3.0, cy - 0.2 + dy),
                             arrowprops=dict(arrowstyle="-|>", color=COLOR, lw=0.5, mutation_scale=4))


def build():
    code = "ПР3.ПЭПС.005 Э3"
    s = PR3Sheet(196, 168, title="", code=code, author="Васин С.А.", group="ЭФБО-17-24")

    # ---- DD1: МК-51 (КМ1816ВЕ51 / AT89C51), DIP-40 ----
    left1 = [(1 + i, f"P1.{i}", "P1.3" if i == 3 else "") for i in range(8)] + [(9, "RST", "RST")] + \
            [(10 + i, f"P3.{i}", "") for i in range(6)] + \
            [(16, "P3.6/WR", ""), (17, "P3.7/RD", ""), (18, "XTAL2", "XTAL2"), (19, "XTAL1", "XTAL1")]
    right1 = [(39 - i, f"P0.{i}/AD{i}", "") for i in range(8)] + \
             [(31, "EA", "+5V"), (30, "ALE", ""), (29, "PSEN", "")] + \
             [(28 - i, f"P2.{7 - i}", "") for i in range(8)]
    s.ic("DD1", "МК-51 (8051), DIP-40", 24, 16, 22, left=left1, right=right1,
         top=[(40, "VCC", "+5V")], bottom=[(20, "GND", "GND")])

    # ---- внешние элементы ----
    y = 114
    s.part("ZQ1", "XTAL", 14, y, "12 МГц", ("XTAL1", "XTAL2"))
    s.part("C1", "C", 32, y, "30 пФ", ("XTAL1", "GND"))
    s.part("C2", "C", 48, y, "30 пФ", ("XTAL2", "GND"))
    s.part("C3", "C", 64, y, "10 мкФ", ("+5V", "RST"))
    s.part("R1", "R", 80, y, "8,2 кОм", ("RST", "GND"))
    s.part("R2", "R", 94, y, "270 Ом", ("P1.3", "N1"))
    s.meter("PA1", "A", 114, y, "", ("N1", "N2"))
    s.part("HL1", "LED", 138, y, "красный", ("N2", "GND"), lab="l")
    s.led_arrows(138, y)
    s.meter("PV1", "V", 160, y, "", ("N2", "GND"))
    s.text(64, 104, "PA1, PV1 – мультиметр в режимах измерения тока и напряжения: PA1 включён последовательно со светодиодом HL1,\nPV1 – параллельно HL1. "
                     "Одноимённые цепи соединены; «+» приборов – к более высокому потенциалу.", 4.6)
    s.text(110, 147 + 11.2, "Светодиод на линии P1.3 МК-51 с измерением тока и напряжения", 6.5, va="center")
    s.text(110, 147 + 15.2, "Схема электрическая принципиальная", 6.5, va="center")

    exp = {
        "P1.3": {"DD1/4", "R2/1"},
        "N1": {"R2/2", "PA1/1"},
        "N2": {"PA1/2", "HL1/1", "PV1/1"},
        "RST": {"DD1/9", "C3/2", "R1/1"},
        "XTAL1": {"DD1/19", "ZQ1/1", "C1/1"},
        "XTAL2": {"DD1/18", "ZQ1/2", "C2/1"},
        "+5V": {"DD1/40", "DD1/31", "C3/1"},
        "GND": {"DD1/20", "C1/2", "C2/2", "R1/2", "HL1/2", "PV1/2"},
    }
    print(f"схема {code}:")
    if not s.check_nets(exp):
        sys.exit(1)
    s.save(os.path.join(OUT, "pr3.png"), os.path.join(OUT, "pr3.pdf"))


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    build()
