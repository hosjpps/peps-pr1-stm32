"""Рисунки ПР5 по журналу эмуляции ../sim/results.json и расчёту ../sim/atmega32_model.json:
диаграммы PA7-PA0 (аналог Logic Analyzer) и модель индикатора (нарисована по коду порта, не фотография).
Запуск: uv run --with matplotlib python plot_display.py"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Polygon, Circle, Rectangle  # noqa: E402

import indicator as ind  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
R = json.load(open(os.path.join(SIM, "results.json"), encoding="utf-8"))
A = json.load(open(os.path.join(SIM, "atmega32_model.json"), encoding="utf-8"))
F_CPU = 8e6
RED, BLUE, GRAY = "#a01010", "#0b4ea2", "#888888"


def pin_states(log):
    """[(t_us, [состояния PA0..PA7: 0, 1 или None (линия не управляется)])] по журналу GPIOA."""
    pts, crl = [(0.0, [None] * 8)], 0x44444444           # после сброса: плавающие входы
    for cyc, kind, val, odr in log:
        if kind == "CRL":
            crl = val
        st = [None if ((crl >> (4 * i)) & 3) == 0 else (odr >> i) & 1 for i in range(8)]
        if st != pts[-1][1]:
            pts.append((cyc / F_CPU * 1e6, st))
    return pts


def la_draw(ax, pts, x_scale, x_end, labels=True, digit_of=None, sym=False):
    """Каналы PA7 (сверху) ... PA0 и строка шины с шестнадцатеричным кодом."""
    pitch = 1.35
    for ch in range(8):
        base = ch * pitch
        xs, ys = [], []
        for i, (t, st) in enumerate(pts):
            t1 = pts[i + 1][0] if i + 1 < len(pts) else x_end / x_scale
            v = st[ch]
            a, b = t * x_scale, min(t1 * x_scale, x_end)
            if a >= x_end:
                break
            if v is None:
                ax.plot([a, b], [base + 0.45] * 2, color=GRAY, lw=0.8, ls=(0, (2, 2)))
                xs, ys = [], []
                continue
            if not xs:
                xs, ys = [a], [base + 0.9 * v]
            xs += [a, b]
            ys += [base + 0.9 * v] * 2
            if i + 1 < len(pts) and pts[i + 1][1][ch] is None:
                ax.plot(xs, ys, color=RED, lw=1.0)
                xs, ys = [], []
        if xs:
            ax.plot(xs, ys, color=RED, lw=1.0)
        ax.text(-x_end * 0.012, base + 0.45, f"PA{ch}", ha="right", va="center", fontsize=6.5, color=RED)
    # шина
    y0 = -1.9
    for i, (t, st) in enumerate(pts):
        t1 = pts[i + 1][0] if i + 1 < len(pts) else x_end / x_scale
        a, b = t * x_scale, min(t1 * x_scale, x_end)
        if a >= x_end or b - a <= 0:
            continue
        if all(v is not None for v in st):
            code = sum(v << k for k, v in enumerate(st))
            ax.add_patch(Rectangle((a, y0), b - a, 1.2, fill=False, ec=BLUE, lw=0.8))
            if labels and (b - a) > x_end * 0.05:
                d = ind.CODES.index(code) if code in ind.CODES else None
                txt = f"0x{code:02X}" + (f" ({d})" if d is not None and digit_of is not False else "")
                ax.text((a + b) / 2, y0 + 0.6, txt, ha="center", va="center", fontsize=6.5, color=BLUE)
    ax.text(-x_end * 0.012, y0 + 0.6, "PA7..PA0", ha="right", va="center", fontsize=6.5, color=BLUE)
    ax.set_xlim(0, x_end)
    ax.set_ylim(-2.3, 7 * pitch + 1.4)
    ax.set_yticks([])
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(labelsize=6)
    ax.grid(axis="x", color="#cccccc", lw=0.3)


def fig_static(digits, fname, title_note):
    fig, axs = plt.subplots(2, 2, figsize=(6.3, 4.9))
    for ax, d in zip(axs.ravel(), digits):
        r = R["static"][str(d)]
        la_draw(ax, pin_states(r["log"]), 1.0, 30.0)
        ax.set_xlabel("t, мкс от сброса", fontsize=6.5)
        ax.set_title(f"цифра {d}: ожидается 0x{ind.CODES[d]:02X}, на PA7..PA0 0x{r['odr']:02X}", fontsize=7, loc="left")
    fig.suptitle(title_note + "\nпунктир – линия не управляется (вход до настройки CRL)", fontsize=7.5, y=0.998)
    fig.subplots_adjust(left=0.1, right=0.98, top=0.88, bottom=0.08, hspace=0.45, wspace=0.28)
    fig.savefig(os.path.join(SIM, fname), dpi=220)
    plt.close(fig)


def fig_static_atmega(digits, fname):
    """Расчётные (не измеренные) уровни PORTA: пунктир – до записи DDRA, затем 0x00, затем код цифры."""
    fig, axs = plt.subplots(2, 2, figsize=(6.3, 4.9))
    for ax, d in zip(axs.ravel(), digits):
        code = ind.CODES[d]
        pts = [(0.0, [None] * 8), (1.0, [0] * 8), (2.0, [(code >> k) & 1 for k in range(8)])]
        la_draw(ax, pts, 1.0, 4.0)
        ax.set_xticks([])
        ax.set_xlabel("условное время (расчёт, не измерение)", fontsize=6.5)
        ax.set_title(f"цифра {d}: PORTA = 0x{code:02X} по модели", fontsize=7, loc="left")
    fig.suptitle("ATmega32: расчётные уровни PA7..PA0 при статическом выводе (программа не запускалась)\nпунктир – до записи DDRA = 0xFF; затем PORTA = 0x00; затем код цифры", fontsize=7.5, y=0.998)
    fig.subplots_adjust(left=0.1, right=0.98, top=0.88, bottom=0.08, hspace=0.45, wspace=0.28)
    fig.savefig(os.path.join(SIM, fname), dpi=220)
    plt.close(fig)


def seq_pts_ms(changes):
    return [(0.0, [None] * 8)] + [(t / 1000, [(c >> k) & 1 for k in range(8)]) for t, c in changes]


def arrows(ax, times, x_end, y, fmt):
    for a, b in zip(times, times[1:]):
        if b > x_end:
            break
        ax.annotate("", (a, y), (b, y), arrowprops=dict(arrowstyle="<->", lw=0.6, color="black"))
        ax.text((a + b) / 2, y + 0.15, fmt(b - a), ha="center", va="bottom", fontsize=5.6)


def fig_seq():
    s = R["seq"]
    ch = s["changes"]
    pts = seq_pts_ms(ch)
    fig, ax = plt.subplots(figsize=(6.3, 3.7))
    la_draw(ax, pts, 1.0, 3300.0)
    times = [t for t, _ in pts][2:]            # без исходной точки и первой записи (код 0x00 после инициализации)
    for t in times:
        if t < 3300:
            ax.axvline(t, color="#999999", lw=0.4, ls=":")
    arrows(ax, times, 3300, 7 * 1.35 + 1.15, lambda v: f"{v:.3f}".replace(".", ","))
    ax.text(times[0] - 20, 7 * 1.35 + 2.6, "интервалы между сменами кода, мс", fontsize=6, ha="left")
    ax.set_ylim(-2.3, 7 * 1.35 + 3.2)
    ax.set_xlabel("t, мс от сброса (T_симв = 450 мс; TIM2: PSC = 7999, ARR = 449)", fontsize=6.5)
    ax.set_title("STM32F103C8: последовательный вывод 3-1-4-1, PA7..PA0 (эмуляция)",
                 fontsize=7.2, loc="left")
    fig.subplots_adjust(left=0.1, right=0.98, top=0.92, bottom=0.12)
    fig.savefig(os.path.join(SIM, "la_seq.png"), dpi=220)
    plt.close(fig)


def fig_seq_atmega():
    t = A["seq_times_ms"]
    codes = A["seq_codes"]
    pts = [(0.0, [None] * 8), (0.001, [0] * 8)] + [(tt, [(c >> k) & 1 for k in range(8)]) for tt, c in zip(t, codes)]
    fig, ax = plt.subplots(figsize=(6.3, 3.7))
    la_draw(ax, pts, 1.0, 3300.0)
    for tt in t:
        if tt < 3300:
            ax.axvline(tt, color="#999999", lw=0.4, ls=":")
    arrows(ax, t, 3300, 7 * 1.35 + 1.15, lambda v: f"{v:.3f}".replace(".", ","))
    ax.text(t[0] - 20, 7 * 1.35 + 2.6, "расчётные интервалы, мс", fontsize=6, ha="left")
    ax.set_ylim(-2.3, 7 * 1.35 + 3.2)
    ax.set_xlabel("t, мс (расчёт: OCR1A = 56249, предделитель 64, 8 МГц)", fontsize=6.5)
    ax.set_title("ATmega32: РАСЧЁТНАЯ диаграмма вывода 3-1-4-1 (модель, не измерение)", fontsize=7.2, loc="left")
    fig.subplots_adjust(left=0.1, right=0.98, top=0.92, bottom=0.12)
    fig.savefig(os.path.join(SIM, "la_seq_atmega.png"), dpi=220)
    plt.close(fig)


# ---------------------------------------------------------------- модель индикатора
def seg_polys(x, y, w=1.0, h=2.0, t=0.2):
    """Многоугольники сегментов a-g: левый нижний угол (x, y)."""
    m = h / 2
    e = 0.05

    def horiz(y0):
        return [(x + t * 0.5 + e, y0), (x + w - t * 0.5 - e, y0), (x + w - t - e, y0 + t / 2), (x + w - t * 0.5 - e, y0 + t),
                (x + t * 0.5 + e, y0 + t), (x + t + e, y0 + t / 2)]

    def vert(x0, y0):
        return [(x0, y0 + t * 0.5 + e), (x0 + t / 2, y0 + t + e), (x0 + t, y0 + t * 0.5 + e), (x0 + t, y0 + m - t * 0.5 - e),
                (x0 + t / 2, y0 + m - t - e), (x0, y0 + m - t * 0.5 - e)]

    return [horiz(y + h - t), vert(x + w - t, y + m), vert(x + w - t, y), horiz(y), vert(x, y), vert(x, y + m),
            horiz(y + m - t / 2)]


def draw_digit(ax, segs, ox=0.0, oy=0.0):
    ax.add_patch(Rectangle((ox - 0.35, oy - 0.35), 1.9, 2.7, fc="#101010", ec="#444444", lw=1))
    for s, poly in enumerate(seg_polys(ox + 0.1, oy)):
        on = s in segs
        ax.add_patch(Polygon(poly, fc=(0.93, 0.12, 0.1) if on else "#2b1717", ec="none"))
    ax.add_patch(Circle((ox + 1.3, oy + 0.08), 0.1, fc=(0.93, 0.15, 0.1) if 7 in segs else "#2b1717", ec="none"))
    ax.set_xlim(ox - 0.5, ox + 1.7)
    ax.set_ylim(oy - 0.5, oy + 2.5)
    ax.set_aspect("equal")
    ax.axis("off")


def digit_label(segs, shown):
    s = ind.name(segs)
    return f"{s}: " + (f"читается как {shown}" if shown is not None else "не цифра")


def fig_ind_diag():
    seq = R["diag"]
    fig, axs = plt.subplots(2, 4, figsize=(6.3, 3.9))
    for k, d in enumerate(seq):
        good = frozenset(ind.lit(d["code"]))
        bad = frozenset(d["bad"])
        draw_digit(axs[0][k], good)
        axs[0][k].set_title(f"код 0x{d['code']:02X}: {digit_label(good, d['digit'])}", fontsize=6.3)
        draw_digit(axs[1][k], bad)
        axs[1][k].set_title(f"код 0x{d['code']:02X}: {digit_label(bad, d['shown'])}", fontsize=6.3,
                            color="black" if d["shown"] == d["digit"] else RED)
    fig.text(0.01, 0.74, "исправная\nсхема", fontsize=7, rotation=90, va="center", ha="left")
    fig.text(0.01, 0.30, "a и g\nпоменяны", fontsize=7, rotation=90, va="center", ha="left")
    fig.text(0.5, 0.005, "модель индикатора, нарисована по коду порта и схеме подключения (не фотография)", ha="center", fontsize=6.5, style="italic")
    fig.subplots_adjust(left=0.07, right=0.99, top=0.92, bottom=0.05, wspace=0.1, hspace=0.25)
    fig.savefig(os.path.join(SIM, "ind_diag.png"), dpi=220)
    plt.close(fig)


def fig_ind_extra():
    fig = plt.figure(figsize=(6.3, 3.9))
    gs = fig.add_gridspec(2, 4, width_ratios=[1.5, 1, 1, 1], wspace=0.12, hspace=0.3)
    axw = fig.add_subplot(gs[:, 0])
    axw.set_xlim(0, 10)
    axw.set_ylim(-0.8, 7.6)
    axw.axis("off")
    axw.set_title("провода после перестановки", fontsize=6.8)
    for i in range(7):
        y = 6.6 - i
        tgt = ind.SWAP_AG[i]
        y2 = 6.6 - tgt
        col = RED if tgt != i else GRAY
        axw.plot([2.2, 7.4], [y, y2], color=col, lw=1.4 if tgt != i else 0.8)
        axw.text(2.0, y, f"PA{i}", ha="right", va="center", fontsize=7)
        axw.text(7.6, y, "abcdefg"[i], ha="left", va="center", fontsize=7.5)
    for k, d in enumerate((0, 4, 7)):
        good = frozenset(ind.lit(ind.CODES[d]))
        bad = frozenset(ind.lit(ind.CODES[d], ind.SWAP_AG))
        sh = ind.recognized(bad)
        a0 = fig.add_subplot(gs[0, k + 1])
        draw_digit(a0, good)
        a0.set_title(f"цифра {d}: {digit_label(good, d)}", fontsize=6.0)
        a1 = fig.add_subplot(gs[1, k + 1])
        draw_digit(a1, bad)
        a1.set_title(f"{digit_label(bad, sh)}", fontsize=6.0, color=RED)
    fig.text(0.5, 0.005, "модель индикатора, нарисована по коду порта и схеме подключения (не фотография)", ha="center", fontsize=6.5, style="italic")
    fig.subplots_adjust(left=0.01, right=0.99, top=0.92, bottom=0.05)
    fig.savefig(os.path.join(SIM, "ind_diag_extra.png"), dpi=220)
    plt.close(fig)


def fig_ind_all():
    fig, axs = plt.subplots(2, 5, figsize=(6.3, 3.3))
    for d, ax in enumerate(axs.ravel()):
        draw_digit(ax, ind.lit(ind.CODES[d]))
        ax.set_title(f"{d}: 0x{ind.CODES[d]:02X}", fontsize=7)
    fig.text(0.5, 0.005, "модель индикатора, нарисована по таблице кодов 9.21 (не фотография)", ha="center", fontsize=6.5, style="italic")
    fig.subplots_adjust(left=0.01, right=0.99, top=0.92, bottom=0.05, wspace=0.05, hspace=0.25)
    fig.savefig(os.path.join(SIM, "ind_all.png"), dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    fig_static([5, 0, 8, 1], "la_static_1.png", "STM32F103C8: статический вывод, диаграммы PA7..PA0 (эмуляция) – цифры 5, 0, 8, 1")
    fig_static([2, 9, 3, 4], "la_static_2.png", "STM32F103C8: статический вывод, диаграммы PA7..PA0 (эмуляция) – цифры 2, 9, 3, 4")
    fig_static_atmega([5, 0, 8, 3], "la_static_atmega.png")
    fig_seq()
    fig_seq_atmega()
    fig_ind_all()
    fig_ind_diag()
    fig_ind_extra()
    print("рисунки сохранены в", SIM)
