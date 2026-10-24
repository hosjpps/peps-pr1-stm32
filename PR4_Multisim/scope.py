"""«Осциллограммы» последовательного порта МК-51 в режиме 0 по модели на основе трассы uCsim (sim/results.json).

Multisim недоступен на macOS, поэтому картинка строится не снимком прибора, а по модели:
  - кварц 12 МГц, машинный цикл 1 мкс; режим 0: один бит за машинный цикл, скорость fосц/12 = 1 Мбит/с;
  - t = 0 - начало команды MOV SBUF,@R1 первого байта (момент по счётчику тактов uCsim); 8 битовых ячеек
    по 1 мкс подряд от этого момента (по uCsim флаг TI установлен через 8-9 мкс после начала записи);
  - канал A: RXD (P3.0) - данные, младший бит первым; канал B: TXD (P3.1) - тактовые импульсы сдвига,
    период 1 мкс, скважность 50 %: низкий уровень первую половину ячейки, высокий - вторую;
  - данные меняются одновременно со спадом такта, нарастающий фронт - в середине ячейки (приёмник типа
    74HC164 защёлкивает бит по нарастающему фронту: запас по установке и удержанию по 0,5 мкс);
  - вне передачи RXD и TXD - «1»; флаг TI - по измерению uCsim (установлен в 8-9 мкс, сброшен командой JBC к 12-й мкс).
Запуск: python3 scope.py  (после sim/run_all.py)
"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.family"] = ["Times New Roman", "DejaVu Serif"]
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "schematics")
RES = json.load(open(os.path.join(HERE, "sim", "results.json"), encoding="utf-8"))
T0 = RES["writes"][0]["t_us"]
TI_SET, TI_CLR = 8.0, 12.0          # относительно начала команды записи в SBUF (uCsim: TI = 1 после 8 < t <= 9 мкс)


def bits(b):
    return [(b >> i) & 1 for i in range(8)]


def waves(writes, t_end):
    """Ломаные RXD, TXD, TI для списка (t, байт) относительно t = 0 первого байта."""
    rx, tx, ti = [(-5.0, 5.0)], [(-5.0, 5.0)], [(-5.0, 0.0)]

    def put(w, t, v):
        w.append((t, w[-1][1]))
        w.append((t, v))

    for t, b in writes:
        for j, bit in enumerate(bits(b)):
            c = t + j
            put(rx, c, 5.0 * bit)
            put(tx, c, 0.0)
            put(tx, c + 0.5, 5.0)
        put(rx, t + 8, 5.0)
        put(ti, t + TI_SET, 5.0)
        put(ti, t + TI_CLR, 0.0)
    for w in (rx, tx, ti):
        w.append((t_end, w[-1][1]))
    return rx, tx, ti


def draw(name, win, trace_off, title, note, labelled):
    writes = [((w["t_us"] - T0), w["byte"]) for w in RES["writes"][:3]]
    rx, tx, ti = waves(writes, win[1] + 5)
    fig = plt.figure(figsize=(160 / 25.4, 118 / 25.4))
    top, bottom, h = 0.86, 0.16, (0.86 - 0.16) / 3
    axi = fig.add_axes([0.10, top + 0.005, 0.86, 0.085])
    axi.set_xlim(*win)
    axi.set_ylim(0, 1)
    axi.axis("off")
    # полоса команд: трасса одного периода, повторяется через 20 мкс
    t = 0.0
    for k in range(0, 3):
        t = 20.0 * k
        for s in RES["trace"]:
            t0, t1 = t, t + s["cycles"]
            t = t1
            if t1 <= win[0] or t0 >= win[1]:
                continue
            op = s["op"].split(" ")[0]
            if op == "MOV" and "SBUF" in s["op"]:
                op = "MOV SBUF,@R1"
            axi.add_patch(plt.Rectangle((t0, 0.05), t1 - t0, 0.9, fc="#e9f0fb" if op.startswith("MOV SBUF") else "#f4f4f4",
                                        ec="#555", lw=0.5))
            vis = min(t1, win[1]) - max(t0, win[0])
            if vis >= 1.5 or (vis >= 0.9 and len(op) < 5):
                axi.text((max(t0, win[0]) + min(t1, win[1])) / 2, 0.5, op if vis >= 2 or len(op) < 5 else op[:4],
                         ha="center", va="center", fontsize=4.8 if len(op) > 6 else 5.2)
    rows = [("Канал A: RXD (P3.0) - данные, LSB первым", rx, "#1a7f37"),
            ("Канал B: TXD (P3.1) - тактовые импульсы сдвига", tx, "#b3261e"),
            ("Флаг TI (SCON.1), по измерению uCsim", ti, "#1f4e9c")]
    axs = []
    for i, (lab, w, col) in enumerate(rows):
        ax = fig.add_axes([0.10, top - (i + 1) * h + 0.02, 0.86, h - 0.05])
        ax.plot([p[0] for p in w], [p[1] for p in w], color=col, lw=1.2)
        ax.set_xlim(*win)
        ax.set_ylim(-2.0, 8.0)
        ax.set_yticks([0, 5])
        ax.set_xticks(range(int(win[0]), int(win[1]) + 1))
        ax.set_xticklabels([str(k - int(win[0])) for k in range(int(win[0]), int(win[1]) + 1)] if False else
                           [str(k) for k in range(int(win[0]), int(win[1]) + 1)])
        ax.grid(True, color="#bbb", lw=0.4)
        ax.tick_params(labelsize=5.5, length=2)
        ax.set_ylabel("U, В", fontsize=6)
        ax.set_title(lab, fontsize=6.2, loc="right", pad=1.5)
        if i < 2:
            ax.set_xticklabels([])
        axs.append(ax)
    # подписи битов
    for tb, b in writes:
        if tb + 8 < win[0] or tb > win[1]:
            continue
        for j, bit in enumerate(bits(b)):
            c = tb + j
            if win[0] <= c and c + 1 <= win[1] and (labelled is None or (tb, j) in labelled or tb in labelled):
                axs[0].text(c + 0.5, 5.9 if bit else 0.7, f"D{j}={bit}", ha="center", va="bottom", fontsize=5.2)
    axs[2].set_xlabel("t, мкс  (1 мкс/дел; 5 В/дел)   t = 0 - начало записи в SBUF первого байта", fontsize=6.5)
    for ax, (tb, b) in ((axs[0], writes[0]), ):
        pass
    fig.text(0.10, 0.01, title + "\n" + note, fontsize=5.4, color="#333", va="bottom")
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(OUT, name + "." + ext), dpi=250)
    plt.close(fig)


def main():
    draw("scope_byte1", (-1.0, 13.0), 0, "Передача первого байта 31h = 00110001b (младший бит первым: 1, 0, 0, 0, 1, 1, 0, 0).",
         "Модель по трассе симулятора uCsim (12 МГц), не снимок Multisim. Допущение: данные меняются со спадом такта, приёмник защёлкивает по нарастающему фронту.",
         None)
    draw("scope_boundary", (6.0, 26.0), 0, "Граница между байтами 31h и 32h: пауза 12 мкс - накладные расходы цикла опроса TI и подготовки следующего байта.",
         "Модель по трассе симулятора uCsim (12 МГц), не снимок Multisim. Допущение: данные меняются со спадом такта, приёмник защёлкивает по нарастающему фронту.",
         None)
    print("ok")


if __name__ == "__main__":
    main()
