"""Рисунки ПР7 по sim/results.json (после firmware/emulate_adc.py).
Запуск: uv run --with matplotlib --with numpy python plot_adc.py
Выход (папка sim): term_common.png, term_variant.png, adc_char.png, term_diag.png, usart_frame.png, avg_series.png.
Окна терминала и вольтметра - модель: рисуются из строк, принятых моделью Virtual Terminal, а не снимки Proteus."""
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "firmware"))
SIM = os.path.join(HERE, "sim")
R = json.load(open(os.path.join(SIM, "results.json"), encoding="utf-8"))
plt.rcParams.update({"font.size": 9, "axes.titlesize": 9, "axes.labelsize": 9, "font.family": "DejaVu Sans"})
VREF = 3.3


def vis(b):
    """Байт -> символ для окна терминала (как показал бы терминал: ASCII, остальное - cp1251, управляющие - □)."""
    if b == 13 or b == 10:
        return ""
    if 32 <= b < 127:
        return chr(b)
    if b >= 128:
        try:
            return bytes([b]).decode("cp1251")
        except UnicodeDecodeError:
            return "□"
    return "□"


def panel(ax, title, u_set_v, lines, caption=None):
    """Мини-схема: DC Voltmeter (задано в модели) над окном Virtual Terminal с принятыми строками."""
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.6)
    ax.axis("off")
    ax.text(5, 6.35, title, ha="center", va="center", fontsize=9, fontweight="bold")
    ax.add_patch(FancyBboxPatch((1.2, 4.3), 7.6, 1.5, boxstyle="round,pad=0.02", fc="#1b1b1b", ec="#555", lw=1))
    ax.text(5, 5.05, f"{u_set_v:.3f} V".replace(".", ","), ha="center", va="center", color="#7CFC00",
            family="DejaVu Sans Mono", fontsize=13, fontweight="bold")
    ax.text(0.25, 5.05, "PV1", ha="left", va="center", fontsize=7, color="#444")
    ax.add_patch(Rectangle((0.2, 0.15), 9.6, 3.7, fc="#0c0c0c", ec="#777", lw=1))
    ax.add_patch(Rectangle((0.2, 3.5), 9.6, 0.35, fc="#3a3a3a", ec="#777", lw=1))
    ax.text(0.4, 3.675, "Virtual Terminal (модель)", ha="left", va="center", fontsize=6.5, color="white")
    for i, ln in enumerate(lines[:4]):
        ax.text(0.45, 3.0 - 0.55 * i, ln, ha="left", va="center", color="#d8d8d8", family="DejaVu Sans Mono", fontsize=7.6)
    if caption:
        ax.text(5, -0.15, caption, ha="center", va="top", fontsize=7)


def fig_term_common():
    c = R["common_poll"]["levels"]
    fig, axs = plt.subplots(2, 3, figsize=(6.6, 5.0))
    for ax, lv in zip(axs.flat, c):
        panel(ax, f"{lv['pct']} % VREF, опрос", lv["pct"] / 100 * VREF, [lv["lines"][0]["text"].strip()] * 1 +
              [lv["lines"][1]["text"].strip()])
    lv = R["common_irq"]["levels"][0]
    panel(axs.flat[5], "50 % VREF, прерывание", 0.5 * VREF, [ln["text"].strip() for ln in lv["lines"]])
    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.03, wspace=0.05, hspace=0.12)
    fig.savefig(os.path.join(SIM, "term_common.png"), dpi=200)
    plt.close(fig)


def fig_term_variant():
    fig, axs = plt.subplots(1, 3, figsize=(6.6, 2.5))
    for ax, i, lv in zip(axs, (1, 2, 3), R["variant"]["levels"]):
        panel(ax, f"Точка {i}: {lv['pct']} % VREF", lv["pct"] / 100 * VREF, [ln["text"].strip() for ln in lv["lines"]])
    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.03, wspace=0.05)
    fig.savefig(os.path.join(SIM, "term_variant.png"), dpi=200)
    plt.close(fig)


def fig_char():
    pts_c = [(lv["pct"] / 100 * VREF, int(lv["lines"][0]["text"].split("=")[1].split()[0]))
             for lv in R["common_poll"]["levels"]]
    pts_v = [(lv["pct"] / 100 * VREF, int(lv["lines"][0]["text"].split("=")[1].split()[0]))
             for lv in R["variant"]["levels"]]
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.6, 2.9), gridspec_kw=dict(width_ratios=[1.15, 1]))
    u = np.linspace(0, VREF, 400)
    a.plot(u, u / VREF * 4095, color="#888", lw=1, label="Dрасч = Uвх/VREF·4095")
    a.plot(*zip(*pts_c), "o", color="#1f77b4", ms=5, label="общая часть (ADC3)")
    a.plot(*zip(*pts_v), "s", color="#d62728", ms=5, label="вариант 5 (ADC4)")
    a.set_xlabel("Uвх, В (задано в модели)")
    a.set_ylabel("код D")
    a.set_xlim(-0.08, VREF + 0.08)
    a.set_ylim(-150, 4350)
    a.grid(alpha=0.3)
    a.legend(loc="upper left", fontsize=7)
    a.set_title("Характеристика АЦП")
    lsb = VREF / 4095
    uz = np.linspace(1.6480, 1.6520, 2000)
    code = np.floor(uz / VREF * 4095 + 0.5)
    b.step(uz * 1000, code, where="post", color="#1f77b4", lw=1.2, label="код модели (округление)")
    b.plot(uz * 1000, uz / VREF * 4095, color="#888", lw=0.8, ls="--", label="идеальная прямая")
    b.axvline(1650, color="#d62728", lw=0.8, ls=":")
    b.text(1650.1, 2045.6, "50 % VREF\n(1650 мВ)", color="#d62728", fontsize=6.5, va="bottom")
    b.set_xlabel("Uвх, мВ")
    b.set_ylabel("код D")
    b.set_title(f"Ступени шагом q = {lsb * 1000:.3f} мВ".replace(".", ","))
    b.grid(alpha=0.3)
    b.legend(loc="upper left", fontsize=6.5)
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, "adc_char.png"), dpi=200)
    plt.close(fig)


def wrap(text, n=17):
    return [text[i:i + n] for i in range(0, len(text), n)]


def fig_term_diag():
    d = R["diag"]
    bad = "".join(vis(b) for b in d["d_bytes"])
    fig, axs = plt.subplots(1, 3, figsize=(6.6, 2.6))
    panel(axs[0], "Исправно: 9600", 0.5 * VREF, [t.strip() for t in d["ok"]])
    panel(axs[1], "Терминал 4800", 0.5 * VREF, wrap(bad))
    panel(axs[2], "Восстановлено: 9600", 0.5 * VREF, [t.strip() for t in d["rec"]])
    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.03, wspace=0.05)
    fig.savefig(os.path.join(SIM, "term_diag.png"), dpi=200)
    plt.close(fig)


def fig_frame():
    from emulate_adc import Line, decode_uart, put_frame, sample_frame
    d = R["diag"]
    ph = d["phases"]["diag4800"]
    fr = [f for f in d["tx_frames"] if f[0] >= ph["t_from"] and f[2] == 0x41][0]
    t0 = fr[0]
    tb = 833 / 8e6 * 1e6                           # бит МК по BRR = 833: 104,125 мкс
    line = Line()
    for f in d["tx_frames"]:
        if t0 - 1 <= f[0] < t0 + 3000:
            put_frame(line, f[0], f[2], tb)
    tt = 1e6 / 4800
    first = sample_frame(line, t0, tt)               # None: ложный старт
    frames = decode_uart(line, 4800, t0 + 1, t0 + 2150)
    fig, ax = plt.subplots(figsize=(6.6, 3.3))
    ts = np.linspace(t0 - 100, t0 + 2150, 4000)
    ax.step(ts - t0, [line.at(t) for t in ts], where="post", color="#1f77b4", lw=1.4)
    ax.set_ylim(-0.55, 1.85)
    ax.set_yticks([0, 1])
    ax.set_xlim(-100, 2150)
    for k in range(0, 21):
        ax.axvline(k * tb, color="#ddd", lw=0.4)
    names = ["старт"] + [f"D{i}" for i in range(8)] + ["стоп"]
    for frame in (0, 1):
        for i, nm in enumerate(names):
            ax.text((10 * frame + i + 0.5) * tb, 1.32, nm, ha="center", fontsize=5.8, color="#444")
    ax.text(5 * tb, 1.65, "'A' = 0x41", ha="center", fontsize=7.5)
    ax.text(15 * tb, 1.65, "'D' = 0x44", ha="center", fontsize=7.5)
    for i in range(20):
        ax.plot((i + 0.5) * tb, line.at(t0 + (i + 0.5) * tb), "o", color="#2ca02c", ms=3.5, zorder=5)
    # терминал 4800: стартовый фронт t0, выборки в середине своих бит (208,3 мкс)
    for k in range(11):
        x = t0 + (k + 0.5) * tt
        if x < t0 + 2150:
            ax.axvline(k * tt, color="#d62728", lw=0.7, ls="--")
            ax.plot(k * tt + tt / 2, line.at(x), "v", color="#d62728", ms=5, zorder=6)
    ax.annotate("выборка «старта» = 1\n-> ложный старт, кадр отброшен", xy=(tt / 2, 1), xytext=(235, 0.5),
                fontsize=6.5, color="#d62728", arrowprops=dict(arrowstyle="->", color="#d62728", lw=0.7))
    ax.plot([], [], "o", color="#2ca02c", ms=4, label="середины бит МК (9600): верные выборки")
    ax.plot([], [], "v", color="#d62728", ms=5, label="выборки терминала 4800 от первого фронта")
    ax.plot([], [], "--", color="#d62728", lw=0.8, label="границы бит терминала (208,3 мкс)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), fontsize=6.5, ncol=1, frameon=False)
    ax.set_xlabel("t, мкс от начала кадра 'A'")
    ax.set_ylabel("PA9")
    ax.set_title("Бит МК 104,125 мкс, бит терминала 208,3 мкс: два бита МК на один бит терминала", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, "usart_frame.png"), dpi=200)
    plt.close(fig)
    return first, frames


def fig_avg():
    a = R["avg"]
    n = np.arange(1, 31)
    fig, ax = plt.subplots(figsize=(6.6, 2.7))
    ax.plot(n, a["raw30"], "o-", color="#999", ms=3.2, lw=0.8, label=f"одиночные коды, диапазон {a['rng_raw']}")
    ax.plot(n, a["avg30"], "s-", color="#d62728", ms=3.2, lw=1.0, label=f"среднее по 16 (целое), диапазон {a['rng_avg']}")
    ax.axhline(2047.5, color="#1f77b4", lw=0.8, ls="--", label="Dрасч = 2047,5")
    ax.set_xlabel("номер отсчёта")
    ax.set_ylabel("код D")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.17), frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, "avg_series.png"), dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    fig_term_common()
    fig_term_variant()
    fig_char()
    fig_term_diag()
    first, frames = fig_frame()
    fig_avg()
    print("рисунки готовы; кадр 'A' на 4800:", first, "; далее", [hex(f["byte"]) for f in frames])
