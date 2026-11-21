"""Диаграммы ПР6 (аналог Logic Analyzer и DC Voltmeter/Oscilloscope Proteus): код PA7…PA0 берётся из журнала
эмуляции sim/results.json (STM32) или из расчёта по значениям регистров (ATmega32, программа не запускалась),
напряжение — из модели матрицы r2r_model.py. Запуск: uv run --with matplotlib --with numpy python plot_dac.py"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import r2r_model as m  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "sim")
RED, BLUE, GRAY = "#a01010", "#1f3f8f", "#999999"
PLAT = {"stm32": dict(name="STM32F103C8", uh=3.3, r_out=30.0), "avr": dict(name="ATmega32", uh=5.0, r_out=25.0)}
FAULT = {7: m.R2}          # вариант 5: резистор R между узлами D6 и D7 заменён на 2R

plt.rcParams.update({"font.size": 8, "axes.titlesize": 8.5, "axes.labelsize": 8, "xtick.labelsize": 7,
                     "ytick.labelsize": 7, "axes.spines.top": False, "axes.spines.right": False})


def comma(ax, axis="y"):
    fmt = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}".replace(".", ","))
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(fmt)


def la_panel(ax, segs, t0, t1):
    """Logic Analyzer: segs = [(t, код)] — код действует с момента t до следующей точки."""
    ts = [t0] + [t for t, _ in segs if t0 < t < t1] + [t1]
    codes = []
    cur = segs[0][1]
    for t, c in segs:
        if t <= t0:
            cur = c
    codes.append(cur)
    codes += [c for t, c in segs if t0 < t < t1]
    for bit in range(8):
        y0 = (7 - bit) * 1.25
        lv = [(c >> bit) & 1 for c in codes]
        ax.step(ts, [y0 + 0.8 * v for v in lv] + [y0 + 0.8 * lv[-1]], where="post", color=BLUE, lw=0.9)
        ax.text(t0 - (t1 - t0) * 0.012, y0 + 0.4, f"D{bit}", ha="right", va="center", fontsize=6.5, color=BLUE)
    ax.set_ylim(-0.3, 8 * 1.25)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_xlim(t0, t1)


def analog(ax, segs, t0, t1, cv, uh, color=RED, lw=1.0, label=None):
    ts = [t0] + [t for t, _ in segs if t0 < t < t1] + [t1]
    cur = segs[0][1]
    for t, c in segs:
        if t <= t0:
            cur = c
    codes = [cur] + [c for t, c in segs if t0 < t < t1]
    vs = [cv[c] for c in codes]
    ax.step(ts, vs + [vs[-1]], where="post", color=color, lw=lw, label=label)
    ax.set_xlim(t0, t1)
    ax.set_ylim(-0.04 * uh, 1.08 * uh)
    ax.grid(color="#dddddd", lw=0.4)
    ax.set_ylabel("Uвых, В")
    comma(ax)


def stairs(codes, hold_ms, p, fname, title, note=None):
    cv = m.curve(p["uh"], r_out=p["r_out"])
    segs = [(i * hold_ms, c) for i, c in enumerate(codes)]
    t1 = len(codes) * hold_ms
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.4, 4.6), sharex=True, gridspec_kw=dict(height_ratios=[1.5, 1]))
    la_panel(a1, segs, 0, t1)
    a1.set_title(title, loc="left")
    for t, c in segs:
        a1.text(t + hold_ms / 2, 8 * 1.25 + 0.15, f"D = {c}\n{c:08b}", ha="center", va="bottom", fontsize=6.5)
    a1.set_ylim(-0.3, 8 * 1.25 + 2.2)
    analog(a2, segs, 0, t1, cv, p["uh"])
    for t, c in segs:
        a2.text(t + hold_ms / 2, cv[c] + 0.05 * p["uh"], f"{cv[c]:.3f}".replace(".", ",") + " В", ha="center",
                fontsize=6.5, color=RED)
    a2.set_xlabel("t, мс" + (f"   ({note})" if note else ""))
    comma(a2, "x")
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, fname), dpi=200)
    plt.close(fig)


def ramp_segments(p, journal=None):
    """Журнал пилы: STM32 — из эмуляции, ATmega32 — по значениям регистров (t = k·1 мс)."""
    if journal:
        return [(t / 1000.0, c) for t, c in journal]
    return [(k * 1.0, k % 256) for k in range(1601)]


def ramp_overview(segs, zero_t, p, fname, title, t1, mark_n, note, first_bracket=True):
    cv = m.curve(p["uh"], r_out=p["r_out"])
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.4, 4.4), sharex=True, gridspec_kw=dict(height_ratios=[1.3, 1.5]))
    la_panel(a1, segs, 0, t1)
    a1.set_title(title, loc="left")
    analog(a2, segs, 0, t1, cv, p["uh"])
    marks = zero_t[:mark_n]
    for i, t in enumerate(marks):
        for a in (a1, a2):
            a.axvline(t, color=GRAY, ls="--", lw=0.7)
    pts = [0.0] + marks
    for i in range(len(marks)):
        a_, b_ = pts[i], pts[i + 1]
        if i == 0 and not first_bracket:
            continue
        a2.annotate("", xy=(a_, 0.5 * p["uh"]), xytext=(b_, 0.5 * p["uh"]),
                    arrowprops=dict(arrowstyle="<->", lw=0.7, color="black"))
        lab = f"T{i} = {b_ - a_:.3f}".replace(".", ",") + " мс" if i else "256 мс"
        a2.text((a_ + b_) / 2, 0.52 * p["uh"], lab, ha="center", va="bottom", fontsize=6.5,
                bbox=dict(fc="white", ec="none", pad=0.5))
    a2.set_xlabel("t, мс   (" + note + ")")
    comma(a2, "x")
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, fname), dpi=200)
    plt.close(fig)


def ramp_zoom(segs, p, fname, title):
    cv = m.curve(p["uh"], r_out=p["r_out"])
    wins = [(-0.5, 8.5), (252.5, 261.5)]
    fig, ax = plt.subplots(2, 2, figsize=(7.4, 4.4), gridspec_kw=dict(height_ratios=[1.3, 1.3]))
    for j, (t0, t1) in enumerate(wins):
        la_panel(ax[0][j], segs, t0, t1)
        analog(ax[1][j], segs, t0, t1, cv, p["uh"])
        ax[1][j].set_xlabel("t, мс")
        ax[1][j].set_xticks(range(int(np.ceil(t0)), int(t1) + 1))
        ax[1][j].set_ylim(-0.04 * p["uh"], 1.08 * p["uh"]) if j else ax[1][j].set_ylim(-0.005, 0.12)
        ax[0][j].set_xticks([])
        ax[0][j].spines["bottom"].set_visible(False)
        ax[0][j].set_title(["Начало пилы: шаг 1 мс", "Переход 255 → 0 (конец периода)"][j], loc="left")
        if j:
            ax[1][j].set_ylabel("")
    fig.suptitle(title, x=0.01, ha="left", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, fname), dpi=200)
    plt.close(fig)


def diag(p, fname, title):
    uh, ro = p["uh"], p["r_out"]
    q = uh / 256
    good = m.curve(uh, r_out=ro)
    bad = m.curve(uh, r_out=ro, r_series=FAULT)
    codes = np.arange(256)
    fig, ax = plt.subplots(2, 2, figsize=(7.4, 5.4))
    a = ax[0][0]
    a.plot(codes, codes * q, color="black", lw=0.8, ls="--", label="идеал UH·D/256")
    a.plot(codes, good, color=BLUE, lw=1.0, label="исправная схема")
    a.plot(codes, bad, color=RED, lw=1.0, label="R7 → 2R")
    a.set_xlabel("код D")
    a.set_ylabel("Uвых, В")
    a.set_title("Передаточная характеристика", loc="left")
    a.legend(fontsize=6.5, frameon=False, loc="upper left")
    a.grid(color="#dddddd", lw=0.4)
    comma(a)
    a = ax[0][1]
    a.plot(codes, (good - codes * q) / q, color=BLUE, lw=1.0, label="исправная схема")
    a.plot(codes, (bad - codes * q) / q, color=RED, lw=1.0, label="R7 → 2R")
    a.set_xlabel("код D")
    a.set_ylabel("ошибка, шагов q")
    a.set_title("Отклонение от идеальной прямой", loc="left")
    a.grid(color="#dddddd", lw=0.4)
    a.legend(fontsize=6.5, frameon=False, loc="upper right")
    comma(a)
    a = ax[1][0]
    w_good = [m.vout(1 << b, uh, r_out=ro) / q for b in range(8)]
    w_bad = [m.vout(1 << b, uh, r_out=ro, r_series=FAULT) / q for b in range(8)]
    x = np.arange(8)
    a.bar(x - 0.27, [2 ** b for b in range(8)], 0.27, color="#cccccc", label="номинал 2^k")
    a.bar(x, w_good, 0.27, color=BLUE, label="исправная")
    a.bar(x + 0.27, w_bad, 0.27, color=RED, label="R7 → 2R")
    a.set_yscale("log")
    a.set_xticks(x)
    a.set_xticklabels([f"D{b}" for b in range(8)])
    a.set_ylabel("вес разряда, шагов q")
    a.set_title("Вес каждого разряда (код 2^k)", loc="left")
    a.legend(fontsize=6.5, frameon=False, loc="upper left")
    a = ax[1][1]
    lo, hi = 118, 138
    a.plot(codes[lo:hi], good[lo:hi], "o-", color=BLUE, ms=2.5, lw=0.8, label="исправная схема")
    a.plot(codes[lo:hi], bad[lo:hi], "o-", color=RED, ms=2.5, lw=0.8, label="R7 → 2R")
    a.set_xlabel("код D")
    a.set_ylabel("Uвых, В")
    a.set_title("Переход 127 → 128 (увеличено)", loc="left")
    a.set_xticks(range(lo, hi, 4))
    a.grid(color="#dddddd", lw=0.4)
    a.legend(fontsize=6.5, frameon=False, loc="upper left")
    comma(a)
    fig.suptitle(title, x=0.01, ha="left", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, fname), dpi=200)
    plt.close(fig)


def diag_ramp(p, segs, fname, title):
    uh, ro = p["uh"], p["r_out"]
    fig, ax = plt.subplots(3, 1, figsize=(7.4, 5.2), sharex=True)
    cases = [("Исправная схема (до изменения)", {}, BLUE), ("R7 заменён на 2R", FAULT, RED),
             ("После восстановления R7 = 10 кОм", {}, BLUE)]
    for a, (lab, rs, col) in zip(ax, cases):
        cv = m.curve(uh, r_out=ro, r_series=rs)
        analog(a, segs, 0, 800, cv, uh, color=col)
        a.set_title(lab, loc="left")
    ax[-1].set_xlabel("t, мс")
    comma(ax[-1], "x")
    fig.suptitle(title, x=0.01, ha="left", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, fname), dpi=200)
    plt.close(fig)


def main():
    res = json.load(open(os.path.join(SIM, "results.json"), encoding="utf-8"))
    s, a = PLAT["stm32"], PLAT["avr"]
    ramp = res["ramp"]
    segs = ramp_segments(s, ramp["journal"])
    zero_t = res["ramp_zero_times_ms"]
    note_sim = "журнал эмуляции прошивки"
    stairs([0, 64, 128, 192, 255], 20, s, "stm32_stairs.png",
           "STM32F103C8, UH = 3,3 В: ступени 0, 64, 128, 192, 255", note="составная диаграмма из пяти прогонов эмулятора")
    stairs([95, 152, 226], 20, s, "stm32_codes_v5.png", "STM32F103C8, UH = 3,3 В: коды варианта 5 (95, 152, 226)",
           note="составная диаграмма из трёх прогонов эмулятора")
    ramp_overview(segs, zero_t, s, "stm32_ramp3.png", "STM32F103C8: пила, STEP_MS = 1 мс, три периода", 800, 3, note_sim)
    ramp_overview(segs, zero_t, s, "stm32_ramp5.png", "STM32F103C8: пять измеренных периодов пилы (T1…T5 между переходами 255 → 0)", 1560, 6, note_sim, False)
    ramp_zoom(segs, s, "stm32_ramp_zoom.png", "STM32F103C8: начало пилы и переход 255 → 0 (журнал эмуляции)")
    diag(s, "stm32_diag.png", "STM32F103C8, UH = 3,3 В: диагностика «один R заменён на 2R» (расчёт по модели)")
    diag_ramp(s, segs, "stm32_diag_ramp.png", "STM32F103C8: пила до изменения, с неисправностью и после восстановления (модель)")

    segs_a = ramp_segments(a)
    zero_a = [256.0 * k for k in range(1, 7)]
    note_calc = "расчёт по регистрам, программа не запускалась"
    stairs([0, 64, 128, 192, 255], 20, a, "avr_stairs.png",
           "ATmega32, UH = 5,0 В: ступени 0, 64, 128, 192, 255 (расчёт по модели; программа не запускалась)",
           note="расчётная диаграмма")
    ramp_overview(segs_a, zero_a, a, "avr_ramp3.png",
                  "ATmega32: пила, STEP_MS = 1 мс, три периода (расчёт; программа не запускалась)", 800, 3, note_calc)
    diag(a, "avr_diag.png", "ATmega32, UH = 5,0 В: диагностика «один R заменён на 2R» (расчёт по модели)")


if __name__ == "__main__":
    main()
