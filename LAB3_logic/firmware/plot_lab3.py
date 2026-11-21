"""Рисунки ЛР № 3 по журналу эмуляции ../sim/results.json: временные диаграммы и «кадры» индикатора
(модель, построенная по журналу записей в порты). Запуск: uv run --with matplotlib python plot_lab3.py"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Polygon, Rectangle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
R = json.load(open(os.path.join(SIM, "results.json"), encoding="utf-8"))
RED, BLUE, GREY, GOLD = "#a01010", "#0b4ea2", "#9a9a9a", "#e8a400"
FS = 7.5


def steps_xy(pts, t_end):
    """Ломаная «ступенькой» по списку (t, значение)."""
    xs, ys = [], []
    for i, (t, v) in enumerate(pts):
        tn = pts[i + 1][0] if i + 1 < len(pts) else t_end
        xs += [t, tn]
        ys += [v, v]
    return xs, ys


def clean(ax, xlabel=None):
    ax.set_yticks([])
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(labelsize=FS - 0.5)
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=FS)


# ---------------------------------------------------------------- 1. светодиод по уровню на входе
def led_cases():
    fig, axes = plt.subplots(6, 1, figsize=(6.4, 6.6), sharex=True,
                             gridspec_kw=dict(height_ratios=[0.55, 1, 0.9, 0.55, 1, 0.9], hspace=0.55))
    for blk, (prog, title) in enumerate((("led_input", "а) led_input.c: PA0 — вход с подтяжкой вверх (CNF = 10, ODR0 = 1)"),
                                          ("led_floating", "б) led_floating.c: PA0 — плавающий вход (CNF = 01); в положении Z — модель наводки"))):
        d = R["led"][prog]
        a_gen, a_pin, a_led = axes[3 * blk: 3 * blk + 3]
        st = d["steps"]
        for i, (t, lv) in enumerate(st):
            t1 = st[i + 1][0] if i + 1 < len(st) else 60
            if lv == "Z":
                a_gen.add_patch(Rectangle((t, 0.15), t1 - t, 0.7, fc="#e3e3e3", ec=GREY, hatch="///", lw=0.5))
            else:
                a_gen.add_patch(Rectangle((t, 0.15), t1 - t, 0.7, fc="#dbe8f7" if lv == "1" else "#f3dede", ec=GREY, lw=0.5))
            a_gen.text((t + t1) / 2, 0.5, {"0": "0 (GND)", "1": "1 (+3,3 В)", "Z": "Z (разомкнуто)"}[lv], ha="center", va="center",
                       fontsize=FS - 0.5, bbox=dict(fc="white", ec="none", pad=1.0, alpha=0.85) if lv == "Z" else None)
        a_gen.set_xlim(0, 60)
        a_gen.set_ylim(0, 1)
        a_gen.set_title(title, fontsize=FS + 0.5, loc="left")
        a_gen.set_ylabel("генератор S1", fontsize=FS - 0.5, rotation=0, ha="right", va="center")
        clean(a_gen)
        pin = [(t / 1000, v) for t, v in d["pin"]]
        xs, ys = steps_xy(pin, 60)
        a_pin.plot(xs, ys, color=BLUE, lw=1.0)
        for i, (t, lv) in enumerate(st):
            if lv == "Z":
                t1 = st[i + 1][0] if i + 1 < len(st) else 60
                a_pin.axvspan(t, t1, color="#fff1d0" if prog == "led_floating" else "#e8f0e8", lw=0)
        a_pin.set_ylim(-0.3, 1.4)
        a_pin.set_ylabel("уровень, который\nчитает IDR\n(PA0)", fontsize=FS - 0.5, rotation=0, ha="right", va="center")
        a_pin.set_yticks([0, 1])
        a_pin.set_yticklabels(["0", "1"], fontsize=FS - 0.5)
        for s in ("top", "right"):
            a_pin.spines[s].set_visible(False)
        led = [(t / 1000, v) for t, v in d["led"]]
        xs, ys = steps_xy(led, 60)
        a_led.fill_between(xs, 0, ys, color=GOLD, alpha=0.75, lw=0)
        a_led.plot(xs, ys, color=RED, lw=1.0)
        a_led.set_ylim(-0.1, 1.3)
        a_led.set_ylabel("светодиод PA1\n(1 — горит)", fontsize=FS - 0.5, rotation=0, ha="right", va="center")
        clean(a_led)
    axes[2].set_xlabel("")
    axes[5].set_xlabel("время, мс (модель: 1 команда = 1 такт, 8 МГц)", fontsize=FS)
    for a in axes:
        a.set_xlim(0, 60)
        a.grid(axis="x", color="#dddddd", lw=0.4)
    axes[1].text(25, 1.2, "Z + подтяжка вверх: IDR = 1", ha="center", fontsize=FS - 1)
    axes[1].text(45, 1.2, "Z + подтяжка вверх: IDR = 1", ha="center", fontsize=FS - 1)
    axes[4].text(25, 1.2, "модель наводки", ha="center", fontsize=FS - 1, color="#7a5a00")
    axes[4].text(45, 1.2, "модель наводки", ha="center", fontsize=FS - 1, color="#7a5a00")
    fig.subplots_adjust(left=0.2, right=0.985, top=0.965, bottom=0.07)
    fig.savefig(os.path.join(SIM, "led_cases.png"), dpi=220)
    plt.close(fig)


# ---------------------------------------------------------------- 2. дребезг и фильтр
def bounce():
    b = R["bounce"]
    t0 = b["t0"] * 1000
    fig, axes = plt.subplots(3, 2, figsize=(6.4, 4.3), gridspec_kw=dict(hspace=0.5, wspace=0.12, width_ratios=[1, 1.1]))
    # слева — первое нажатие, справа — сценарий из трёх нажатий и помехи
    zoom = (t0 / 1000 - 2, t0 / 1000 + 22)
    raw = [(t0 / 1000 - 5, 0)] + [(t / 1000, v) for t, v in b["flips"]]
    s3 = [(round(t * 1000) / 1000, v) for t, v in b["sched3"]]
    for col, (xlim, raw_pts) in enumerate((((zoom), raw), ((0, 560), s3))):
        ax_raw, ax_n, ax_f = axes[:, col]
        if col == 0:
            xs, ys = steps_xy(raw_pts, xlim[1])
        else:
            xs, ys = steps_xy([(t, v) for t, v in raw_pts], xlim[1])
        ax_raw.plot(xs, ys, color=BLUE, lw=0.9 if col == 0 else 0.7)
        ax_raw.set_ylim(-0.3, 1.4)
        ax_raw.tick_params(labelsize=FS - 0.5)
        ax_raw.set_yticks([0, 1])
        ax_raw.set_yticklabels(["0", "1"], fontsize=FS - 0.5)
        for s in ("top", "right"):
            ax_raw.spines[s].set_visible(False)
        for ax, key, c in ((ax_n, "naive", RED), (ax_f, "filt3" if col == 1 else "filt", "#0b7a3a")):
            led = [(t / 1000, v) for t, v in b[key]]
            xs, ys = steps_xy(led, xlim[1])
            ax.fill_between(xs, 0, ys, color=GOLD, alpha=0.7, lw=0)
            ax.plot(xs, ys, color=c, lw=1.0)
            ax.set_ylim(-0.1, 1.3)
            clean(ax)
        for ax in axes[:, col]:
            ax.set_xlim(*xlim)
            ax.grid(axis="x", color="#dddddd", lw=0.4)
        if col == 0:
            for ax in axes[:, 0]:
                ax.axvline(t0 / 1000 + 5.0, color=GREY, ls=":", lw=0.7)
            axes[0, 0].text(t0 / 1000 + 5.2, 1.05, "конец\nдребезга", fontsize=FS - 1.5, va="bottom", color="#555555")
            axes[0, 0].set_ylabel("контакт S1\n(PB8)", fontsize=FS - 0.5, rotation=0, ha="right", va="center")
            axes[1, 0].set_ylabel("светодиод,\nбез фильтра\n(NAIVE)", fontsize=FS - 0.5, rotation=0, ha="right", va="center")
            axes[2, 0].set_ylabel("светодиод,\nс фильтром\n10 мс", fontsize=FS - 0.5, rotation=0, ha="right", va="center")
            axes[0, 0].set_title("а) первое нажатие, мс", fontsize=FS + 0.5, loc="left")
            axes[2, 0].set_xlabel("время, мс", fontsize=FS)
        else:
            axes[0, 1].set_title("б) 3 нажатия и помеха 3 мс на 480 мс", fontsize=FS + 0.5, loc="left")
            axes[2, 1].set_xlabel("время, мс", fontsize=FS)
            axes[1, 1].set_title(f"{b['naive_count']} переключений светодиода", loc="right", fontsize=FS - 0.5, color=RED, pad=1)
            axes[2, 1].set_title("3 переключения", loc="right", fontsize=FS - 0.5, color="#0b7a3a", pad=1)
            for ax in axes[:, 1]:
                ax.axvline(480, color=GREY, ls=":", lw=0.7)
            axes[0, 1].text(484, 1.05, "помеха", fontsize=FS - 1.5, va="bottom", color="#555555")
    fig.subplots_adjust(left=0.17, right=0.985, top=0.93, bottom=0.095)
    fig.savefig(os.path.join(SIM, "bounce.png"), dpi=220)
    plt.close(fig)


# ---------------------------------------------------------------- 3. режимы мигания
def modes():
    d = R["modes"]
    plan = d["plan"]
    t_end = 4200
    fig, axes = plt.subplots(3, 1, figsize=(6.4, 3.3), sharex=True, gridspec_kw=dict(hspace=0.4, height_ratios=[0.6, 0.6, 1]))
    for k, (ax, nm) in enumerate(zip(axes[:2], ("S1 (PB8)", "S2 (PB9)"))):
        pts = [(t, (md >> k) & 1) for t, md in plan]
        xs, ys = steps_xy(pts, t_end)
        ax.plot(xs, ys, color=BLUE, lw=1.0)
        ax.set_ylim(-0.3, 1.5)
        ax.set_yticks([0, 1])
        ax.set_yticklabels(["0", "1"], fontsize=FS - 0.5)
        ax.set_ylabel(nm, fontsize=FS - 0.5, rotation=0, ha="right", va="center")
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    led = [(t / 1000, v) for t, v in d["led"]]
    xs, ys = steps_xy(led, t_end)
    axes[2].fill_between(xs, 0, ys, color=GOLD, alpha=0.7, lw=0)
    axes[2].plot(xs, ys, color=RED, lw=0.9)
    axes[2].set_ylim(-0.1, 1.5)
    axes[2].set_ylabel("светодиод PA1\n(1 — горит)", fontsize=FS - 0.5, rotation=0, ha="right", va="center")
    clean(axes[2], "время, мс")
    names = {0: "S2S1 = 00\nвыключен", 1: "01\nмедленно 1 Гц", 2: "10\nбыстро 5 Гц", 3: "11\nпостоянно"}
    for (t, md), (t1, _) in zip(plan, plan[1:] + [(t_end, 0)]):
        for ax in axes:
            ax.axvline(t, color=GREY, ls=":", lw=0.6)
        axes[0].text((t + t1) / 2, 1.55, names[md], ha="center", va="bottom", fontsize=FS - 1.2)
    axes[0].set_xlim(0, t_end)
    fig.subplots_adjust(left=0.17, right=0.985, top=0.83, bottom=0.14)
    fig.savefig(os.path.join(SIM, "modes.png"), dpi=220)
    plt.close(fig)


# ---------------------------------------------------------------- 4. мультиплексирование bin2dec
def mux():
    tl = R["mux"]
    t_end = 8000
    fig, ax = plt.subplots(figsize=(6.4, 2.5))
    for k, (nm, y0) in enumerate((("PC0 (десятки, слева)", 3.2), ("PC1 (единицы, справа)", 1.8))):
        d = k
        xs, ys = [], []
        for a, b, c, s in tl:
            lvl = 0 if c >> d & 1 else 1
            xs += [a, b]
            ys += [y0 + 0.9 * lvl] * 2
        ax.plot(xs, ys, color=RED, lw=1.0)
        ax.text(-80, y0 + 0.45, nm, ha="right", va="center", fontsize=FS - 0.5)
    prev = None
    for a, b, c, s in tl:
        if prev is not None and s == prev[3]:
            prev = (prev[0], b, c, s)
            continue
        if prev is not None and prev[1] - prev[0] > 500:
            ax.add_patch(Rectangle((prev[0], 0.3), prev[1] - prev[0], 0.8, fill=False, ec=BLUE, lw=0.8))
            ax.text((prev[0] + prev[1]) / 2, 0.7, f"0x{prev[3]:02X}", ha="center", va="center", fontsize=FS - 0.5, color=BLUE)
        prev = (a, b, c, s)
    if prev and prev[1] - prev[0] > 500:
        ax.add_patch(Rectangle((prev[0], 0.3), prev[1] - prev[0], 0.8, fill=False, ec=BLUE, lw=0.8))
        ax.text((prev[0] + prev[1]) / 2, 0.7, f"0x{prev[3]:02X}", ha="center", va="center", fontsize=FS - 0.5, color=BLUE)
    ax.text(-80, 0.7, "PA0–PA6\n(код сегментов)", ha="right", va="center", fontsize=FS - 0.5, color=BLUE)
    ax.set_xlim(0, t_end)
    ax.set_ylim(0, 4.4)
    ax.set_xticks(range(0, t_end + 1, 1000))
    ax.set_xticklabels([f"{x / 1000:g}" for x in range(0, t_end + 1, 1000)], fontsize=FS - 0.5)
    ax.grid(axis="x", color="#dddddd", lw=0.4)
    ax.set_yticks([])
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.set_xlabel("время, мс (S4..S1 = 1111, на индикаторе «15»; 1 команда = 1 такт, 8 МГц)", fontsize=FS)
    ax.set_title("bin2dec.c: катоды PC0, PC1 (низкий уровень включает разряд) и код на PA0–PA6",
                 fontsize=FS, loc="left")
    fig.subplots_adjust(left=0.2, right=0.985, top=0.9, bottom=0.2)
    fig.savefig(os.path.join(SIM, "mux.png"), dpi=220)
    plt.close(fig)


# ---------------------------------------------------------------- 5. модель индикатора
def seg_polys(x, y, w=1.0, h=2.0, t=0.2):
    m = h / 2
    e = 0.05

    def horiz(y0):
        return [(x + t * 0.5 + e, y0), (x + w - t * 0.5 - e, y0), (x + w - t - e, y0 + t / 2), (x + w - t * 0.5 - e, y0 + t),
                (x + t * 0.5 + e, y0 + t), (x + t + e, y0 + t / 2)]

    def vert(x0, y0):
        return [(x0, y0 + t * 0.5 + e), (x0 + t / 2, y0 + t + e), (x0 + t, y0 + t * 0.5 + e), (x0 + t, y0 + m - t * 0.5 - e),
                (x0 + t / 2, y0 + m - t - e), (x0, y0 + m - t * 0.5 - e)]

    return [horiz(y + h - t), vert(x + w - t, y + m), vert(x + w - t, y), horiz(y), vert(x, y), vert(x, y + m), horiz(y + m - t / 2)]


def draw_display(ax, duty, ndig):
    """Разряды слева направо PC0 … PC(ndig-1); яркость сегмента нормируется на максимум кадра."""
    peak = max(max(r) for r in duty) or 1.0
    w, gap = 1.0, 0.45
    ax.add_patch(Rectangle((-0.5, -0.6), ndig * (w + gap) + 0.55, 3.2, fc="#101010", ec="#444444", lw=1))
    for pos in range(ndig):
        d = pos
        x = pos * (w + gap) + 0.1
        for s, poly in enumerate(seg_polys(x, 0.0)):
            b = duty[d][s] / peak
            if b < 0.05:
                ax.add_patch(Polygon(poly, fc="#2b1717", ec="none"))
            else:
                ax.add_patch(Polygon(poly, fc=(0.93, 0.12 + 0.1 * (1 - b), 0.1), ec="none", alpha=0.35 + 0.65 * b))
        ax.add_patch(Circle((x + w + 0.12, 0.08), 0.1, fc="#2b1717", ec="none"))
    ax.set_xlim(-0.6, ndig * (w + gap) + 0.15)
    ax.set_ylim(-0.7, 2.7)
    ax.set_aspect("equal")
    ax.axis("off")


def frames(items, name, ncols, figsize, ndig, note="модель индикатора, построена по журналу эмулятора (не фотография)"):
    nrows = (len(items) + ncols - 1) // ncols
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize)
    axes = axes.ravel() if hasattr(axes, "ravel") else [axes]
    for ax in axes[len(items):]:
        ax.axis("off")
    for ax, (duty, title) in zip(axes, items):
        draw_display(ax, duty, ndig)
        ax.set_title(title, fontsize=FS)
    fig.text(0.5, 0.005, note, ha="center", fontsize=FS - 0.5, style="italic")
    fig.subplots_adjust(left=0.01, right=0.99, top=0.9, bottom=0.05, wspace=0.05, hspace=0.45)
    fig.savefig(os.path.join(SIM, name), dpi=200)
    plt.close(fig)


def main():
    led_cases()
    bounce()
    modes()
    mux()
    b = R["bin2dec"]
    items = [(b["frames"][str(v)], f"S4S3S2S1 = {v:04b}: «{v:02d}»") for v in (0, 5, 9, 10, 12, 15)]
    items.append((b["z_all"]["duty"], "все S в Z, подтяжка: «15»"))
    frames(items, "frames_bin2dec.png", 4, (6.4, 3.6), 2)
    c = R["counter"]["frames"]
    frames([(c["0"], "начало: «0»"), (c["1"], "после 1-го нажатия: «1»"), (c["9"], "после 9-го: «9»"), (c["wrap"], "после 10-го: «0»")],
           "frames_counter.png", 4, (6.4, 1.9), 2)
    q = R["bin4"]["frames"]
    frames([(q["1"], "S4..S1 = 0001"), (q["5"], "0101"), (q["10"], "1010"), (q["15"], "1111")],
           "frames_bin4.png", 2, (5.0, 3.0), 4)


if __name__ == "__main__":
    main()
