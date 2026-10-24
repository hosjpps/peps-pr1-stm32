"""Принципиальная схема ПР4 (последовательный порт МК-51 в режиме 0, осциллограф на RXD и TXD) и проверка цепей.

Запуск: python3 draw.py  -> schematics/pr4.png|pdf (ПР4.ПЭПС.006 Э3).
Соединения заданы именами цепей (как метки цепей в Multisim). Список цепей, рассчитанный из тех же данных,
сверяется с ожидаемым (Sheet.check_nets); скрипт завершается с ошибкой при расхождении.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import matplotlib.pyplot as plt  # noqa: E402
from schem import COLOR, Sheet  # noqa: E402

plt.rcParams["font.family"] = ["Times New Roman", "DejaVu Serif"]
OUT = os.path.join(HERE, "schematics")


def build():
    code = "ПР4.ПЭПС.006 Э3"
    s = Sheet(196, 168, title="", code=code, author="Васин С.А.", group="ЭФБО-17-24")

    # ---- DD1: МК-51 (КМ1816ВЕ51 / AT89C51), DIP-40 ----
    left1 = [(1, "P1.0", "P1.0")] + [(1 + i, f"P1.{i}", "") for i in range(1, 8)] + [(9, "RST", "RST"),
             (10, "P3.0/RXD", "RXD"), (11, "P3.1/TXD", "TXD")] + \
            [(10 + i, f"P3.{i}", "") for i in range(2, 6)] + \
            [(16, "P3.6/WR", ""), (17, "P3.7/RD", ""), (18, "XTAL2", "XTAL2"), (19, "XTAL1", "XTAL1")]
    right1 = [(39 - i, f"P0.{i}/AD{i}", "") for i in range(8)] + \
             [(31, "EA", "+5V"), (30, "ALE", ""), (29, "PSEN", "")] + \
             [(28 - i, f"P2.{7 - i}", "") for i in range(8)]
    s.ic("DD1", "МК-51 (8051), DIP-40", 24, 16, 22, left=left1, right=right1,
         top=[(40, "VCC", "+5V")], bottom=[(20, "GND", "GND")])

    # ---- XSC1: двухканальный осциллограф ----
    s.ic("XSC1", "Осциллограф XSC1", 150, 104, 24,
         left=[(1, "A (+)", "RXD"), (2, "A (–)", "GND"), (3, "B (+)", "TXD"), (4, "B (–)", "GND")])
    s.text(142, 134, "Канал A – P3.0 (RXD),\nканал B – P3.1 (TXD)", 5, ha="left")

    # ---- внешние элементы ----
    y = 114
    s.part("ZQ1", "XTAL", 14, y, "12 МГц", ("XTAL1", "XTAL2"))
    s.part("C1", "C", 32, y, "30 пФ", ("XTAL1", "GND"))
    s.part("C2", "C", 48, y, "30 пФ", ("XTAL2", "GND"))
    s.part("C3", "C", 64, y, "10 мкФ", ("+5V", "RST"))
    s.part("R1", "R", 80, y, "8,2 кОм", ("RST", "GND"))
    s.part("R2", "R", 98, y, "330 Ом", ("P1.0", "N1"))
    s.part("HL1", "LED", 128, y, "красный", ("N1", "GND"), lab="l")
    # стрелки излучения светодиода
    cy = y + 7.0 + 3
    for dy in (0, 2.2):
        s.ax.annotate("", xy=(128 + 6.2, cy - 3.2 + dy), xytext=(128 + 3.0, cy - 0.2 + dy),
                      arrowprops=dict(arrowstyle="-|>", color=COLOR, lw=0.5, mutation_scale=4))
    s.text(64, 104, "HL1 включается программой по окончании передачи (P1.0 = 1).\n"
                     "В режиме 0 данные передаются по линии RXD, тактовые импульсы сдвига – по линии TXD.\n"
                     "Одноимённые цепи соединены.", 4.6)
    s.text(110, 147 + 11.2, "Последовательный порт МК-51 в режиме 0, осциллограф на RXD и TXD", 6.5, va="center")
    s.text(110, 147 + 15.2, "Схема электрическая принципиальная", 6.5, va="center")

    exp = {
        "P1.0": {"DD1/1", "R2/1"},
        "N1": {"R2/2", "HL1/1"},
        "RXD": {"DD1/10", "XSC1/1"},
        "TXD": {"DD1/11", "XSC1/3"},
        "RST": {"DD1/9", "C3/2", "R1/1"},
        "XTAL1": {"DD1/19", "ZQ1/1", "C1/1"},
        "XTAL2": {"DD1/18", "ZQ1/2", "C2/1"},
        "+5V": {"DD1/40", "DD1/31", "C3/1"},
        "GND": {"DD1/20", "XSC1/2", "XSC1/4", "C1/2", "C2/2", "R1/2", "HL1/2"},
    }
    print(f"схема {code}:")
    if not s.check_nets(exp):
        sys.exit(1)
    s.save(os.path.join(OUT, "pr4.png"), os.path.join(OUT, "pr4.pdf"))


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    build()
