"""Диаграммы PA1 (аналог Logic Analyzer) по журналу фронтов эмуляции ../sim/results.json.
Запуск: uv run --with matplotlib python plot_tim2.py"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
VDD = 3.3
RED = "#a01010"


def trace(edges, t_end):
    """Ступенчатый сигнал PA1: начальный уровень и переключения."""
    xs, ys = [0.0], [edges[0][1] * VDD]
    for t, lvl in edges[1:]:
        if t / 1000 > t_end:
            break
        xs += [t / 1000, t / 1000]
        ys += [ys[-1], lvl * VDD]
    xs.append(t_end)
    ys.append(ys[-1])
    return xs, ys


def panel(ax, r, t_end, title, show_meas=True, note=None):
    xs, ys = trace(r["edges"], t_end)
    ax.plot(xs, ys, color=RED, lw=1.1)
    ax.set_ylim(-0.8, VDD + 2.3)
    ax.set_xlim(-t_end * 0.02, t_end)
    ax.set_yticks([0, VDD])
    ax.set_yticklabels(["0", "3,3 В"], fontsize=6)
    ax.set_ylabel("PA1", fontsize=7, color=RED, rotation=0, labelpad=14)
    ax.set_title(title, fontsize=7.5, loc="left")
    ax.grid(axis="x", color="#cccccc", lw=0.3)
    ax.tick_params(labelsize=6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ts = [e[0] / 1000 for e in r["edges"][1:] if e[0] / 1000 <= t_end]
    for t in ts:
        ax.axvline(t, color="#999999", lw=0.4, ls=":")
    if show_meas and len(ts) >= 2:
        for i, (a, b) in enumerate(zip(ts, ts[1:])):
            ax.annotate("", (a, VDD + 0.9), (b, VDD + 0.9), arrowprops=dict(arrowstyle="<->", lw=0.6, color="black"))
            ax.text((a + b) / 2, VDD + 1.05, f"{b - a:.3f}".replace(".", ","), ha="center", va="bottom", fontsize=5.4)
        if len(ts) >= 3:
            ax.annotate("", (ts[0], VDD + 2.1), (ts[2], VDD + 2.1),
                        arrowprops=dict(arrowstyle="<->", lw=0.6, color="#0b4ea2"))
            ax.text((ts[0] + ts[2]) / 2, VDD + 2.2, f"период {ts[2] - ts[0]:.3f} мс".replace(".", ","), ha="center", va="bottom",
                    fontsize=5.6, color="#0b4ea2")
    if note:
        ax.text(t_end * 0.5, VDD / 2, note, ha="center", va="center", fontsize=7,
                bbox=dict(boxstyle="round", fc="#fff8dc", ec="#999999", lw=0.5))


def save(fig, name):
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, name), dpi=250)
    plt.close(fig)


def main():
    res = {r["name"]: r for r in json.load(open(os.path.join(SIM, "results.json"), encoding="utf-8"))}
    for key, T, fname, ttl in (("base_250ms", 250, "tim2_base.png", "Базовая часть: T = 250 мс (ARR = 249)"),
                               ("v01_T1_50ms", 50, "tim2_T1.png", "Вариант 1, T1 = 50 мс (ARR = 49)"),
                               ("v01_T2_25ms", 25, "tim2_T2.png", "Вариант 1, T2 = 25 мс (ARR = 24)")):
        fig, ax = plt.subplots(figsize=(6.3, 2.2))
        panel(ax, res[key], T * 7.4, ttl + ": фронты PA1 (интервалы между ними, мс)")
        ax.set_xlabel("t, мс (от запуска счётчика)", fontsize=6.5)
        save(fig, fname)
    items = (("diag_UIE0", "UIE = 0: прерывание запрещено — фронтов нет (флаг UIF установлен)", "нет фронтов: SR.UIF = 1"),
             ("diag_NVIC_OFF", "NVIC выкл.: TIM2_IRQn запрещён — фронтов нет", "нет фронтов: SR.UIF = 1"),
             ("diag_PSC3999", "PSC = 3999: интервал 12,5 мс вместо 25 мс", None),
             ("diag_ARR_PLUS100", "ARR + 100: интервал 125 мс вместо 25 мс", None),
             ("diag_CEN0", "CEN = 0: счётчик остановлен — фронтов нет", "нет фронтов: CNT не изменяется"),
             ("diag_UIF_KEEP", "UIF не очищен после UG: первое прерывание сразу, до истечения интервала", None))
    for part, (sel, fname) in enumerate((((0, 1, 4), "tim2_diag1.png"), ((2, 3, 5), "tim2_diag2.png"))):
        fig, axs = plt.subplots(3, 1, figsize=(6.3, 4.9), sharex=True)
        for ax, i in zip(axs, sel):
            k, ttl, note = items[i]
            panel(ax, res[k], 150, ttl, show_meas=note is None, note=note)
        axs[-1].set_xlabel("t, мс (от запуска счётчика), диаграммы в одном масштабе", fontsize=6.5)
        save(fig, fname)
    print("диаграммы построены")


if __name__ == "__main__":
    main()
