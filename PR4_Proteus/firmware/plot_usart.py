"""
Диаграммы ПР4 по журналам эмуляции (../sim/results.json) - аналог Logic Analyzer и окна Virtual Terminal.
Запуск:  uv run --with matplotlib python plot_usart.py
"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
BLUE, RED, GREY, GREEN = "#1f4e9c", "#a01010", "#777777", "#0a6a0a"


def ru(x, nd=1):
    return f"{x:.{nd}f}".replace(".", ",")


def wave(edges, t_lo, t_hi):
    """Ступенчатая форма по списку фронтов [t, уровень] на отрезке [t_lo, t_hi]."""
    lvl = 1
    for t, v in edges:
        if t <= t_lo:
            lvl = v
    xs, ys = [t_lo], [lvl]
    for t, v in edges:
        if t_lo < t < t_hi:
            xs += [t, t]
            ys += [ys[-1], v]
    xs.append(t_hi)
    ys.append(ys[-1])
    return xs, ys


def level_at(edges, t):
    lvl = 1
    for et, v in edges:
        if et <= t:
            lvl = v
    return lvl


def style(ax, xlabel):
    ax.set_yticks([])
    ax.set_xlabel(xlabel, fontsize=6.5)
    ax.tick_params(labelsize=6)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)


def bits_of(byte):
    return [0] + [(byte >> i) & 1 for i in range(8)] + [1]


LABELS = ["START"] + [f"D{i}" for i in range(8)] + ["STOP"]


def arrow(ax, x0, x1, y, text, color=GREEN, fs=6.2, dy=0.0):
    ax.annotate("", (x0, y), (x1, y), arrowprops=dict(arrowstyle="<->", color=color, lw=0.7, shrinkA=0, shrinkB=0))
    ax.text((x0 + x1) / 2, y - 0.07 + dy, text, ha="center", va="top", fontsize=fs, color=color)


# ------------------------------------------------------------------ 1. кадр 'E' при 38400
def plot_frame(R):
    m = R["measure"]
    t0, tb = m["t_start"], m["tb_meas"]
    baud = round(1e6 / m["tb_nom"])
    rel = [[t - t0, v] for t, v in m["edges"]]
    lo, hi = -0.8 * tb, 11.0 * tb
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    xs, ys = wave(rel, lo, hi)
    ax.plot(xs, ys, color=BLUE, lw=1.3, drawstyle="default")
    bits = bits_of(0x45)
    for i in range(11):
        ax.axvline(i * tb, color="#bbbbbb", lw=0.5, ls=":", ymin=0.18, ymax=0.9)
    for i, (lab, b) in enumerate(zip(LABELS, bits)):
        ax.text((i + 0.5) * tb, 1.52, lab, ha="center", va="bottom", fontsize=6.3, fontweight="bold",
                color=RED if lab in ("START", "STOP") else "black")
        ax.text((i + 0.5) * tb, 1.28, str(b), ha="center", va="bottom", fontsize=7, color=BLUE)
    ax.text(-0.35 * tb, 1.12, "покой", ha="center", fontsize=5.5, color=GREY)
    # измеренные интервалы между фронтами (границы - по фактическим фронтам, в битах)
    edge_bits = [round(t / tb) for t, _ in rel]
    spans = list(zip(edge_bits[:-1], edge_bits[1:]))
    for k, (a, b) in enumerate(spans):
        arrow(ax, a * tb, b * tb, -0.3, "", fs=6.5)
        ax.text((a + b) / 2 * tb, -0.2, f"({k + 1})", ha="center", va="bottom", fontsize=6.5, color=GREEN)
        txt = ru(tb, 1) if b - a == 1 else f"{ru((b - a) * tb, 1)} / {b - a} = {ru(tb, 1)}"
        ax.text((a + b) / 2 * tb, -0.42, txt, ha="center", va="top", fontsize=5.0 if b - a == 1 else 5.4,
                color=GREEN)
    ax.text(hi, -0.95, "числа под стрелками - длительность интервала / число битов, мкс", ha="right", va="top",
            fontsize=5.8, color=GREEN)
    arrow(ax, 0, 10 * tb, -1.95, f"кадр 10 бит = {ru(m['frame_meas'], 2)} мкс", color=RED, fs=7)
    ax.set_xlim(lo, hi)
    ax.set_ylim(-2.35, 2.05)
    style(ax, "t, мкс (отсчёт от стартового фронта; пунктир - границы битов)")
    ax.set_title(f"Кадр символа 'E' (0x45) на линии PA9, {baud} бит/с: измеренная длительность бита "
                 f"Tбит = {ru(m['tb_meas'], 3)} мкс", fontsize=7.5, loc="left")
    ax.text(-0.75 * tb, 0.0, "0", fontsize=6, color=GREY, va="center")
    ax.text(-0.75 * tb, 1.0, "1", fontsize=6, color=GREY, va="center")
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, "usart_frame_E_38400.png"), dpi=250)
    plt.close(fig)


# ------------------------------------------------------------------ 2. диагностика: PA9 как обычный GPIO
def trace(ax, edges, lo, hi, y0, color, label, init=1, note=None):
    """Цифровая линия: высота 0.7, нижний уровень y0."""
    lvl = init
    for t, v in edges:
        if t <= lo:
            lvl = v
    xs, ys = [lo], [lvl]
    for t, v in edges:
        if lo < t < hi:
            xs += [t, t]
            ys += [ys[-1], v]
    xs.append(hi)
    ys.append(ys[-1])
    ax.plot(xs, [y0 + 0.7 * y for y in ys], color=color, lw=1.2)
    ax.text(lo, y0 + 0.35, label, ha="right", va="center", fontsize=6.2, color=color)
    if note:
        ax.text(hi, y0 + 0.35, note, ha="left", va="center", fontsize=5.8, color=color)


def plot_pa9_gpio(R):
    d = R["scenarios"]["diag_gpio"]
    tb = d["tb_us"]
    e1 = next(f for f in d["rx_frames"] if f["byte"] == 0x45)
    wins = [("а) запуск: USART1 передаёт строку, но PA9 переведён в GPIO (CNF9 = 00, ODR9 = 0)",
             0.0, 3 * 10 * tb + 40.0),
            ("б) команда 'E': МК её принимает, PA1 переключается, эхо на PA9 не выходит",
             e1["t0"] - 1.2 * tb, e1["t0"] + 26 * tb)]
    fig, axs = plt.subplots(2, 1, figsize=(6.4, 5.2))
    for ax, (title, lo, hi) in zip(axs, wins):
        pad = 0.012 * (hi - lo)
        trace(ax, d["rx_edges"], lo, hi, 3.0, RED, "PA10 (RX)\nвход от терминала")
        trace(ax, d["txd_edges"], lo, hi, 2.0, GREEN, "TXD внутри\nUSART1")
        trace(ax, d["tx_edges"], lo, hi, 1.0, BLUE, "вывод PA9\n(к RXD терминала)")
        trace(ax, d["led"], lo, hi, 0.0, "#b36b00", "PA1\n(светодиод)", init=0)
        ax.set_xlim(lo, hi)
        ax.set_ylim(-0.2, 3.95)
        style(ax, "t, мкс")
        ax.set_title(title, fontsize=7.0, loc="left")
        ax.set_xlim(lo, hi)
    # подписи
    lo0, hi0 = wins[0][1], wins[0][2]
    axs[0].annotate("PA9: переход 1 → 0 при смене режима, затем постоянный 0", (48.0, 1.0), (260.0, 1.95 - 1.0 + 0.55 - 0.15),
                    fontsize=5.6, color=BLUE, arrowprops=dict(arrowstyle="->", color=BLUE, lw=0.6), ha="left", va="center")
    for k, (a, b, byte, *_) in enumerate(d["tx_frames"][:3]):
        axs[0].text(a + 5 * tb, 2.82, f"'{chr(byte)}'", ha="center", fontsize=6, color=GREEN)
    axs[1].text(e1["t0"] + 5 * tb, 3.78, "терминал передаёт 'E'", ha="center", fontsize=6, color=RED)
    tx_e = [f for f in d["tx_frames"] if f[2] == 0x45][0]
    axs[1].text(tx_e[0] + 5 * tb, 2.82, "эхо 'E' (в USART есть, на выводе нет)", ha="center", fontsize=6, color=GREEN)
    led_on = next(t for t, v in d["led"] if v == 1)
    axs[1].axvline(led_on, color="#b36b00", lw=0.6, ls="--")
    fig.subplots_adjust(left=0.2, right=0.97, top=0.95, bottom=0.07, hspace=0.45)
    fig.savefig(os.path.join(SIM, "usart_pa9_gpio.png"), dpi=250)
    plt.close(fig)


# ------------------------------------------------------------------ 3. начало строки запуска
def plot_start(R):
    d = R["scenarios"]["v05"]
    tb = d["tb_us"]
    baud = round(1e6 / R["measure"]["tb_nom"])
    fr = d["tx_frames"][:3]
    t0 = fr[0][0]
    hi = 3 * 10 * tb + 0.6 * tb
    rel = [[t - t0, v] for t, v in d["tx_edges"]]
    fig, ax = plt.subplots(figsize=(6.4, 2.2))
    xs, ys = wave(rel, -0.6 * tb, hi)
    ax.plot(xs, ys, color=BLUE, lw=1.1)
    for k, (a, b, byte, *_) in enumerate(fr):
        x0 = (a - t0)
        ax.axvline(x0, color=RED, lw=0.7, ls="--", ymin=0.1, ymax=0.9)
        ax.text(x0 + 5 * tb, 1.42, f"'{chr(byte)}' (0x{byte:02X})", ha="center", fontsize=8, fontweight="bold")
        ax.text(x0 + 0.5 * tb, 1.14, "ст", ha="center", fontsize=5.5, color=RED)
        ax.text(x0 + 9.5 * tb, 1.14, "стоп", ha="center", fontsize=5.5, color=RED)
        arrow(ax, x0, x0 + 10 * tb, -0.25, f"кадр {ru(b - a, 0)} мкс", color=GREEN, fs=6.5)
        bits = bits_of(byte)
        for i, bt in enumerate(bits):
            ax.text(x0 + (i + 0.5) * tb, 0.5, str(bt), ha="center", va="center", fontsize=5, color=GREY)
    ax.axvline(30 * tb, color=RED, lw=0.7, ls="--", ymin=0.1, ymax=0.9)
    ax.set_xlim(-0.6 * tb, hi)
    ax.set_ylim(-0.7, 1.85)
    style(ax, "t, мкс (от начала передачи; серые цифры - значения битов кадра: старт, D0..D7, стоп)")
    ax.set_title(f"Начало строки запуска 'PR4-05 STM32 READY' на линии PA9, {baud} бит/с: первые три символа",
                 fontsize=7.5, loc="left")
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, "usart_start_38400.png"), dpi=250)
    plt.close(fig)


# ------------------------------------------------------------------ 4. окна Virtual Terminal
def render(frames, garbage_char="▯"):
    txt = ""
    for fr in frames:
        b = fr["byte"]
        if fr["fe"]:
            txt += garbage_char
        elif b == 13:
            continue
        elif b == 10:
            txt += "\n"
        elif 32 <= b < 127:
            txt += chr(b)
        else:
            txt += garbage_char
    return txt


def window(fname, title_line, text, status, note=None, width=6.4, lines=7):
    """Окно терминала: размеры в дюймах, строка текста 0.21 дюйма."""
    pitch, top_bar, pad = 0.21, 0.28, 0.12
    body_h = lines * pitch + 2 * pad
    H = top_bar + body_h + 0.62
    fig = plt.figure(figsize=(width, H))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(0, H)
    ax.axis("off")
    y_top = H - 0.05
    ax.add_patch(FancyBboxPatch((0.05, H - 0.05 - top_bar - body_h - 0.05), width - 0.1, top_bar + body_h + 0.05,
                                boxstyle="round,pad=0,rounding_size=0.05", fc="#ececec", ec="#555555", lw=0.8))
    ax.add_patch(Rectangle((0.05, y_top - top_bar), width - 0.1, top_bar, fc="#d6d6d6", ec="#555555", lw=0.8))
    ax.text(0.15, y_top - top_bar / 2, "Virtual Terminal", fontsize=8, va="center", fontweight="bold")
    ax.text(width - 0.15, y_top - top_bar / 2, title_line, fontsize=7, va="center", ha="right", color="#333333")
    y_body = y_top - top_bar - 0.03
    ax.add_patch(Rectangle((0.12, y_body - body_h), width - 0.24, body_h, fc="#101010", ec="#555555", lw=0.6))
    body = text.split("\n")
    for i, ln in enumerate(body[:lines]):
        ax.text(0.2, y_body - pad - i * pitch, ln, fontsize=9, family="DejaVu Sans Mono", color="#e8e8e8", va="top")
    last = min(len(body), lines) - 1
    ax.add_patch(Rectangle((0.2 + len(body[last]) * 9 * 0.6 / 72, y_body - pad - last * pitch - 0.17), 0.07, 0.17,
                           fc="#e8e8e8", ec="none"))
    ax.text(0.12, 0.34, status, fontsize=7, va="center", ha="left")
    if note:
        ax.text(width - 0.12, 0.12, note, fontsize=6, va="center", ha="right", color=GREY, style="italic")
    fig.savefig(os.path.join(SIM, fname), dpi=250)
    plt.close(fig)


def plot_windows(R):
    S = R["scenarios"]

    def full(sc, names):
        out = []
        for n in names:
            out += next(p for p in S[sc]["phases"] if p["name"] == n)["frames"]
        return out

    def led(sc):
        return " → ".join(str(v) for _, v in S[sc]["led"])

    window("term_base_9600.png", "9600 бод, 8N1",
           render(full("base", ["start", "hello", "c1", "c2"])),
           f"Ввод с клавиатуры терминала: Hello, A, A.   Светодиод PA1 по ходу ввода: {led('base')} (после 'A' переключается)",
           "модель Virtual Terminal, вывод эмулятора", lines=3)
    window("term_v05_38400.png", "38400 бод, 8N1",
           render(full("v05", ["start", "hello", "c1", "c2"])),
           f"Ввод с клавиатуры терминала: Hello, E, E.   Светодиод PA1 по ходу ввода: {led('v05')} (после 'E' переключается)",
           "модель Virtual Terminal, вывод эмулятора", lines=3)
    g = full("diag_gpio", ["start", "hello", "c1", "c2"])
    assert len(g) == 1 and g[0]["fe"]
    window("term_diag_pa9_gpio.png", "38400 бод, 8N1 (PA9 = GPIO)",
           "▯",
           "PA9 - обычный GPIO: строки запуска и эха нет (▯ - обрыв линии, постоянный 0). Ввод Hello, E, E: "
           f"светодиод PA1 {led('diag_gpio')}",
           "модель Virtual Terminal, вывод эмулятора", lines=3)


def main():
    R = json.load(open(os.path.join(SIM, "results.json"), encoding="utf-8"))
    plot_frame(R)
    plot_pa9_gpio(R)
    plot_start(R)
    plot_windows(R)
    print("диаграммы построены")


if __name__ == "__main__":
    main()
