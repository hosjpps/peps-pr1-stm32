"""Диаграммы ПР3: P1.3(t) за три цикла по данным uCsim и режим светодиода по расчётной модели.

Рис. 1 (schematics/timing_p13.png): уровень на P1.3 за первые 3 цикла (моменты переключений - из sim/results.json,
т. е. из счётчика тактов симулятора) и расчётные ток/напряжение светодиода (модель led_model.py).
Рис. 2 (schematics/led_loadline.png): ВАХ диода и нагрузочная прямая R2 - рабочая точка.
Запуск: python3 scope.py  (после sim/run_all.py)
"""
import json
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import led_model as m  # noqa: E402

plt.rcParams["font.family"] = ["Times New Roman", "DejaVu Serif"]
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "schematics")


def timing():
    res = json.load(open(os.path.join(HERE, "sim", "results.json"), encoding="utf-8"))
    mod = m.results()
    edges = [(t / 1e6, pc == res["addr"]["led_on"]) for pc, t in res["edges"][:6]]   # (время, 1 = включение), с
    u_on, i_on = mod["ideal"]["U_V"], mod["ideal"]["I_A"] * 1e3
    t_end = 9.6
    xs, p1, iv, uv = [0.0], [5.0], [0.0], [0.0]      # к моменту 0 вывод ещё не настроен: после сброса P1 = FFh
    xs, p1, iv, uv = [0.0], [0.0], [0.0], [0.0]
    for t, on in edges:
        for arr, a, b in ((p1, 0.0, 5.0), (iv, 0.0, i_on), (uv, 0.0, u_on)):
            arr += [a if on else b, b if on else a]
        xs += [t, t]
    xs.append(t_end)
    for arr in (p1, iv, uv):
        arr.append(arr[-1])
    fig, axs = plt.subplots(3, 1, figsize=(160 / 25.4, 128 / 25.4), sharex=True,
                            gridspec_kw={"height_ratios": [1.2, 1, 1], "hspace": 0.18})
    for ax, ys, lab, col, yl, ylim in (
            (axs[0], p1, "P1.3 (вывод 4 МК), по трассе uCsim", "#1a7f37", "U, В", (-2.6, 8.2)),
            (axs[1], iv, "I(HL1) - расчёт по модели (показание PA1)", "#b3261e", "I, мА", (-2.5, 15)),
            (axs[2], uv, "U(HL1) - расчёт по модели (показание PV1)", "#1f4e9c", "U, В", (-0.5, 2.8))):
        ax.plot(xs, ys, color=col, lw=1.3)
        ax.set_xlim(-0.2, t_end)
        ax.set_ylim(*ylim)
        ax.grid(True, color="#bbb", lw=0.4)
        ax.set_ylabel(yl, fontsize=7)
        ax.tick_params(labelsize=6.5)
        ax.set_title(lab, fontsize=7, loc="right", pad=2)
    axs[1].set_yticks([0, round(i_on, 2)])
    axs[1].set_yticklabels(["0", f"{i_on:.2f}".replace(".", ",")])
    axs[2].set_yticks([0, round(u_on, 3)])
    axs[2].set_yticklabels(["0", f"{u_on:.3f}".replace(".", ",")])
    axs[0].set_yticks([0, 5])
    axs[2].set_xlabel("t, с", fontsize=7.5)
    axs[2].set_xticks(range(0, 10))
    # размеры интервалов
    for k in range(0, 5, 2):
        t_on, t_off, t_next = edges[k][0], edges[k + 1][0], edges[k + 2][0] if k + 2 < len(edges) else None
        axs[0].annotate("", xy=(t_on, 6.0), xytext=(t_off, 6.0), arrowprops=dict(arrowstyle="<->", lw=0.6))
        axs[0].text((t_on + t_off) / 2, 6.3, f"S = {t_off - t_on:.4f} с".replace(".", ","), ha="center", va="bottom", fontsize=6.5)
        if t_next:
            axs[0].annotate("", xy=(t_off, -1.0), xytext=(t_next, -1.0), arrowprops=dict(arrowstyle="<->", lw=0.6))
            axs[0].text((t_off + t_next) / 2, -2.2, f"K = {t_next - t_off:.4f} с".replace(".", ","), ha="center", va="bottom", fontsize=6.5)
    fig.text(0.07, 0.005, "Моменты переключения P1.3 - из счётчика тактов uCsim (12 МГц); ток и напряжение светодиода - расчёт по "
             "модели диода,\nне показания Multisim. До первого включения (0,8 мс после сброса) светодиод погашен командой CLR P1.3.",
             fontsize=5.8, color="#333", va="bottom")
    fig.subplots_adjust(left=0.09, right=0.98, top=0.97, bottom=0.14)
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(OUT, f"timing_p13.{ext}"), dpi=250)
    plt.close(fig)


def loadline():
    mod = m.results()
    u_on, i_on = mod["ideal"]["U_V"], mod["ideal"]["I_A"] * 1e3
    fig, ax = plt.subplots(figsize=(110 / 25.4, 80 / 25.4))
    us = [k * 0.005 for k in range(0, 421)]
    ax.plot(us, [m.diode_i(u) * 1e3 for u in us], color="#b3261e", lw=1.2, label="ВАХ светодиода HL1 (модель)")
    ax.plot([0, 5], [5 / m.R * 1e3, 0], color="#1f4e9c", lw=1.0, label=f"нагрузочная прямая: (5 В − U) / {m.R:.0f} Ом")
    ax.plot([u_on], [i_on], "ko", ms=4)
    ax.annotate(f"рабочая точка\nU = {u_on:.3f} В, I = {i_on:.2f} мА".replace(".", ","), xy=(u_on, i_on), xytext=(2.6, 14.5), fontsize=7,
                arrowprops=dict(arrowstyle="->", lw=0.6))
    ax.set_xlim(0, 5.2)
    ax.set_ylim(0, 20)
    ax.set_xlabel("U на светодиоде, В", fontsize=8)
    ax.set_ylabel("I, мА", fontsize=8)
    ax.grid(True, color="#bbb", lw=0.4)
    ax.tick_params(labelsize=7)
    ax.legend(fontsize=6.5, loc="upper right", bbox_to_anchor=(1.0, 0.62))
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(OUT, f"led_loadline.{ext}"), dpi=250)
    plt.close(fig)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, HERE)
    timing()
    loadline()
    print("ok")
