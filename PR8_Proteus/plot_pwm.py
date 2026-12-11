"""Временные диаграммы ПР8 (аналог Logic Analyzer Proteus): уровень PA1 из журнала фронтов эмуляции sim/results.json,
на диаграммах отмечены T (между нарастающими фронтами) и tвкл (уровень 1). Запуск: uv run --with matplotlib python plot_pwm.py"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "sim")
RES = json.load(open(os.path.join(SIM, "results.json"), encoding="utf-8"))
BLUE, RED, GRAY = "#1f3f8f", "#a01010", "#999999"

plt.rcParams.update({"font.size": 7, "axes.labelsize": 7, "xtick.labelsize": 6.5, "ytick.labelsize": 6.5,
                     "axes.spines.top": False, "axes.spines.right": False})


def num(v):
    return f"{v:g}".replace(".", ",")


def draw(ax, name, title, n_periods=4.5):
    r = RES[name]
    T, ton = r["meas"]["T"], r["meas"]["ton"]
    rise = r["meas"]["rise"]
    t_end = n_periods * T
    ts = [e[0] for e in r["edges"]] + [t_end]
    lv = [e[1] for e in r["edges"]]
    ax.step(ts, lv + [lv[-1]], where="post", color=BLUE, lw=1.1)
    for x in (rise[0], rise[1], rise[0] + ton):
        ax.plot([x, x], [-0.15, 1.75], color=GRAY, lw=0.5, ls=":")
    ax.annotate("", xy=(rise[1], 1.62), xytext=(rise[0], 1.62), arrowprops=dict(arrowstyle="<->", color=RED, lw=0.8))
    ax.text((rise[0] + rise[1]) / 2, 1.68, f"T = {num(T)} мкс", ha="center", va="bottom", color=RED, fontsize=6.8)
    ax.annotate("", xy=(rise[0] + ton, 1.3), xytext=(rise[0], 1.3), arrowprops=dict(arrowstyle="<->", color=RED, lw=0.8))
    ax.text(rise[0] + ton + T * 0.03, 1.3, f"tвкл = {num(ton)} мкс", ha="left", va="center", color=RED, fontsize=6.8)
    ax.set_xlim(0, t_end)
    ax.set_ylim(-0.2, 2.15)
    ax.set_yticks([0, 1])
    ax.set_ylabel("PA1")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: num(round(v / 1000, 3))))
    ax.set_xticks([k * T for k in range(0, int(n_periods) + 1)])
    ax.set_title(title, loc="left", fontsize=7, pad=2)


def single(name, title, out):
    fig, ax = plt.subplots(figsize=(4.3, 1.75))
    draw(ax, name, title)
    ax.set_xlabel("t, мс")
    fig.tight_layout(pad=0.4)
    fig.savefig(os.path.join(SIM, out), dpi=300)
    plt.close(fig)


single("common_1000Hz_25", "1 кГц, COMPARE = 250 (D = 25 %)", "pwm_common_25.png")
single("common_1000Hz_50", "1 кГц, COMPARE = 500 (D = 50 %)", "pwm_common_50.png")
single("common_1000Hz_75", "1 кГц, COMPARE = 750 (D = 75 %)", "pwm_common_75.png")
single("v05_400Hz_30", "400 Гц, COMPARE = 750 (D1 = 30 %)", "pwm_v05_d1.png")
single("v05_400Hz_80", "400 Гц, COMPARE = 2000 (D2 = 80 %)", "pwm_v05_d2.png")

fig, axs = plt.subplots(3, 1, figsize=(4.3, 4.6), sharex=True)
draw(axs[0], "v05_400Hz_80", "а) до изменения: CCER = 0x0010 (CC2P = 0), CCR2 = 2000")
draw(axs[1], "diag_inv_400Hz_80", "б) инверсия: CCER = 0x0030 (CC2P = 1), CCR2 = 2000")
draw(axs[2], "diag_restored_400Hz_80", "в) после восстановления: CCER = 0x0010 (CC2P = 0)")
axs[2].set_xlabel("t, мс")
fig.tight_layout(pad=0.4, h_pad=0.6)
fig.savefig(os.path.join(SIM, "pwm_diag.png"), dpi=300)
print("ok")
