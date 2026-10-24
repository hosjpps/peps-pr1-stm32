"""Рисунки ЛР № 2 по журналу эмуляции ../sim/results.json: временная диаграмма динамической индикации и
кадры «как на индикаторе» (модель, построенная по журналу записей в порты).
Запуск: uv run --with matplotlib python plot_7seg.py"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Polygon, Circle, Rectangle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
R = json.load(open(os.path.join(SIM, "results.json"), encoding="utf-8"))
F_CPU = 8e6
VDD = 3.3
RED = "#a01010"
BLUE = "#0b4ea2"
CODES = [0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F]


# ---------------------------------------------------------------- диаграмма динамической индикации
def timing():
    tl = [(a / F_CPU * 1e3, b / F_CPU * 1e3, c, s) for a, b, c, s in R["dynamic_tl"]]
    log = R["dynamic_log"]
    t_end = 32.0
    fig = plt.figure(figsize=(7.4, 5.6))
    gs = fig.add_gridspec(2, 1, height_ratios=[1.35, 1], hspace=0.45)
    ax = fig.add_subplot(gs[0])
    names = ["PC0 (разряд 1)", "PC1 (разряд 2)", "PC2 (разряд 3)", "PC3 (разряд 4)"]
    for d in range(4):
        y0 = 4 * 1.5 + 1.2 - d * 1.5 + 0.4
        xs, ys = [], []
        for a, b, c, s in tl:
            lvl = 0 if c >> d & 1 else 1            # катод включён — низкий уровень
            xs += [max(a, 0), min(b, t_end)]
            ys += [y0 + 0.9 * lvl] * 2
        ax.plot(xs, ys, color=RED, lw=1.0, drawstyle="default")
        ax.text(-0.5, y0 + 0.45, names[d], ha="right", va="center", fontsize=7)
    ax.text(-0.5, 0.5, "PA0–PA7\n(код сегментов)", ha="right", va="center", fontsize=7, color=BLUE)
    for a, b, c, s in tl:
        if min(b, t_end) - max(a, 0) > 1.0:
            ax.add_patch(Rectangle((max(a, 0), 0.1), min(b, t_end) - max(a, 0), 0.8, fill=False, ec=BLUE, lw=0.8))
            ax.text((max(a, 0) + min(b, t_end)) / 2, 0.5, f"0x{s:02X}", ha="center", va="center", fontsize=7, color=BLUE)
    ax.set_xlim(0, t_end)
    ax.set_ylim(-0.1, 8.0)
    ax.set_yticks([])
    ax.set_xlabel("время, мс (1 команда = 1 такт, 8 МГц)", fontsize=7)
    ax.set_xticks(range(0, 33, 2))
    ax.tick_params(labelsize=6.5)
    ax.grid(axis="x", color="#cccccc", lw=0.3)
    for s_ in ("top", "right", "left"):
        ax.spines[s_].set_visible(False)
    ax.set_title("Динамическая индикация числа 2026: катоды PC0–PC3 (низкий уровень включает разряд) и код на PA0–PA7",
                 fontsize=7.5, loc="left")
    holds = [(a, b) for a, b, c, s in tl if c == 1 and b - a > 1]
    if len(holds) >= 1:
        a, b = holds[0]
        ax.annotate("", (a, 8.9), (b, 8.9), arrowprops=dict(arrowstyle="<->", lw=0.6))
        ax.text((a + b) / 2, 9.0, f"{b - a:.3f} мс".replace(".", ","), ha="center", fontsize=6.5)
        a2 = [a for a, b, c, s in tl if c == 1 and b - a > 1]
        if len(a2) >= 2:
            ax.annotate("", (a2[0], 9.7), (a2[1], 9.7), arrowprops=dict(arrowstyle="<->", lw=0.6, color=BLUE))
            ax.text((a2[0] + a2[1]) / 2, 9.8, f"период цикла {a2[1] - a2[0]:.3f} мс".replace(".", ","), ha="center",
                    fontsize=6.5, color=BLUE)
    ax.set_ylim(-0.1, 10.5)

    # увеличенный фрагмент: переход от разряда 1 к разряду 2
    ax2 = fig.add_subplot(gs[1])
    ev = [e for e in log if 16000 < e[0] < 16100]
    t0 = ev[0][0] - 6
    t1 = ev[-1][0] + 10
    rows = {"PC0": [(t0, 0)], "PC1": [(t0, 1)], "PA": []}
    pa = [(t0, 0x5B)]
    for t, port, reg, val, odr in ev:
        if port == "C":
            for k, nm in enumerate(("PC0", "PC1")):
                rows[nm].append((t, odr >> k & 1))
        else:
            pa.append((t, odr))
    ax2.set_xlim(0, (t1 - t0) / F_CPU * 1e6)
    for nm, y0 in (("PC0", 5.0), ("PC1", 3.4)):
        pts = rows[nm]
        xs, ys = [], []
        for i, (t, v) in enumerate(pts):
            tn = pts[i + 1][0] if i + 1 < len(pts) else t1
            xs += [(t - t0) / F_CPU * 1e6, (tn - t0) / F_CPU * 1e6]
            ys += [y0 + 0.9 * v] * 2
        ax2.plot(xs, ys, color=RED, lw=1.0)
        ax2.text(-0.03, y0 + 0.45, nm, ha="right", va="center", fontsize=7, transform=ax2.get_yaxis_transform())
    for i, (t, v) in enumerate(pa):
        tn = pa[i + 1][0] if i + 1 < len(pa) else t1
        xa, xb = (t - t0) / F_CPU * 1e6, (tn - t0) / F_CPU * 1e6
        ax2.add_patch(Rectangle((xa, 1.6), xb - xa, 0.8, fill=False, ec=BLUE, lw=0.8))
        ax2.text((xa + xb) / 2, 2.0, f"0x{v:02X}", ha="center", va="center", fontsize=7, color=BLUE)
    ax2.text(-0.03, 2.0, "PA0–PA7", ha="right", va="center", fontsize=7, color=BLUE, transform=ax2.get_yaxis_transform())
    labels = ["GPIOA->ODR = код", "GPIOC->BSRR = 0x000F", "GPIOC->BRR = 1 << pos"]
    for i_, ((t, port, reg, val, odr), lab) in enumerate(zip(ev, labels)):
        x = (t - t0) / F_CPU * 1e6
        ax2.axvline(x, color="#999999", lw=0.5, ls=":")
        ax2.text(x + (-0.03 if i_ == 0 else 0.03), 6.3 if i_ != 1 else 6.9, f"{lab}\nt = {t - ev[0][0]} такт.",
                 fontsize=6, ha="right" if i_ == 0 else "left", va="bottom")
    ax2.set_ylim(1.2, 7.9)
    ax2.set_yticks([])
    ax2.set_xlabel("время, мкс (увеличенный фрагмент переключения разряда 1 → 2)", fontsize=7)
    ax2.tick_params(labelsize=6.5)
    for s_ in ("top", "right", "left"):
        ax2.spines[s_].set_visible(False)
    ax2.set_title("Порядок записей по листингу методички: код нового разряда, гашение, включение", fontsize=7.5,
                  loc="left")
    fig.subplots_adjust(left=0.14, right=0.98, top=0.93, bottom=0.08)
    fig.savefig(os.path.join(SIM, "seg_timing.png"), dpi=220)
    plt.close(fig)


# ---------------------------------------------------------------- модель индикатора
def seg_polys(x, y, w=1.0, h=2.0, t=0.2):
    """Многоугольники сегментов a–g одного разряда: левый нижний угол (x, y)."""
    m = h / 2
    e = 0.05
    def horiz(y0):
        return [(x + t * 0.5 + e, y0), (x + w - t * 0.5 - e, y0), (x + w - t - e, y0 + t / 2), (x + w - t * 0.5 - e, y0 + t),
                (x + t * 0.5 + e, y0 + t), (x + t + e, y0 + t / 2)]

    def vert(x0, y0):
        return [(x0, y0 + t * 0.5 + e), (x0 + t / 2, y0 + t + e), (x0 + t, y0 + t * 0.5 + e), (x0 + t, y0 + m - t * 0.5 - e),
                (x0 + t / 2, y0 + m - t - e + 0.0), (x0, y0 + m - t * 0.5 - e)]

    return [
        horiz(y + h - t),                 # a
        vert(x + w - t, y + m),           # b
        vert(x + w - t, y),               # c
        horiz(y),                         # d
        vert(x, y),                       # e
        vert(x, y + m),                   # f
        horiz(y + m - t / 2),             # g
    ]


def draw_display(ax, duty, shown_dots=True):
    """4 разряда; duty[d][s] — доля свечения сегмента; яркость нормируется на максимум кадра."""
    peak = max(max(r) for r in duty) or 1.0
    w, gap = 1.0, 0.45
    ax.add_patch(Rectangle((-0.5, -0.6), 4 * (w + gap) + 0.55, 3.2, fc="#101010", ec="#444444", lw=1))
    for d in range(4):
        x = d * (w + gap) + 0.1
        for s, poly in enumerate(seg_polys(x, 0.0)):
            b = duty[d][s] / peak
            if b < 0.05:
                ax.add_patch(Polygon(poly, fc="#2b1717", ec="none"))
            else:
                ax.add_patch(Polygon(poly, fc=(0.93, 0.12 + 0.1 * (1 - b), 0.1), ec="none", alpha=0.35 + 0.65 * b))
        b = duty[d][7] / peak
        ax.add_patch(Circle((x + w + 0.12, 0.08), 0.1, fc="#2b1717" if b < 0.05 else (0.93, 0.15, 0.1), ec="none"))
    ax.set_xlim(-0.6, 4 * (w + gap) + 0.15)
    ax.set_ylim(-0.7, 2.7)
    ax.set_aspect("equal")
    ax.axis("off")


def frames(items, name, ncols, figsize):
    nrows = (len(items) + ncols - 1) // ncols
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize)
    axes = axes.ravel() if hasattr(axes, "ravel") else [axes]
    for ax in axes[len(items):]:
        ax.axis("off")
    for ax, (duty, title) in zip(axes, items):
        draw_display(ax, duty)
        ax.set_title(title, fontsize=7.5)
    fig.text(0.5, 0.005, "модель индикатора, построена по журналу эмулятора (не фотография)", ha="center",
             fontsize=7, style="italic")
    fig.subplots_adjust(left=0.01, right=0.99, top=0.93, bottom=0.04, wspace=0.05, hspace=0.25)
    fig.savefig(os.path.join(SIM, name), dpi=200)
    plt.close(fig)


def main():
    timing()
    st = R["static"]
    frames([
        (st["5"]["duty"], "а) статика: цифра 5 в разряде 1"),
        (st["4"]["duty"], "б) статика: цифра 4"),
        (st["7"]["duty"], "в) статика: цифра 7"),
        (R["switch"]["open_a"]["duty"], "г) 2026 (PB0 = 1 или не подключён)"),
        (R["switch"]["low"]["duty"], "д) 2006 (PB0 = 0)"),
        (R["dot"]["duty"], "е) 20.26 (точка dp в разряде 2)"),
    ], "frames_main.png", 3, (7.4, 3.6))
    c = R["counter"]["frames"]
    frames([(c[k]["duty"], f"счётчик: {k}") for k in ("00.00", "00.01", "00.59", "01.00")],
           "frames_counter.png", 2, (6.0, 3.6))


if __name__ == "__main__":
    main()
