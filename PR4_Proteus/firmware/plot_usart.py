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
STARTUP = "PR4-01 STM32 READY\r\n"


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


# ------------------------------------------------------------------ 1. кадр 'A' при 2400
def plot_frame_a(R):
    m = R["measure"]
    t0, tb = m["t_start"], m["tb_meas"]
    edges = m["edges"]
    rel = [[t - t0, v] for t, v in edges]
    lo, hi = -0.8 * tb, 11.0 * tb
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    xs, ys = wave(rel, lo, hi)
    ax.plot(xs, ys, color=BLUE, lw=1.3, drawstyle="default")
    bits = bits_of(0x41)
    for i in range(11):
        ax.axvline(i * tb, color="#bbbbbb", lw=0.5, ls=":", ymin=0.18, ymax=0.9)
    for i, (lab, b) in enumerate(zip(LABELS, bits)):
        ax.text((i + 0.5) * tb, 1.52, lab, ha="center", va="bottom", fontsize=6.3, fontweight="bold",
                color=RED if lab in ("START", "STOP") else "black")
        ax.text((i + 0.5) * tb, 1.28, str(b), ha="center", va="bottom", fontsize=7, color=BLUE)
    ax.text(-0.4 * tb, 1.06, "покой", ha="center", fontsize=5.5, color=GREY)
    # пять измеренных интервалов
    spans = [(0, 1), (1, 2), (2, 7), (7, 8), (8, 9)]
    for k, (a, b) in enumerate(spans):
        arrow(ax, a * tb, b * tb, -0.3, "", fs=6.5)
        ax.text((a + b) / 2 * tb, -0.2, f"({k + 1})", ha="center", va="bottom", fontsize=6.5, color=GREEN)
        txt = ru(tb, 1) if b - a == 1 else f"{ru((b - a) * tb, 1)} / {b - a} = {ru(tb, 1)}"
        ax.text((a + b) / 2 * tb, -0.42, txt, ha="center", va="top", fontsize=5.8, color=GREEN)
    ax.text(hi, -0.95, "числа под стрелками - длительность интервала / число битов, мкс", ha="right", va="top",
            fontsize=5.8, color=GREEN)
    arrow(ax, 0, 10 * tb, -1.95, f"кадр 10 бит = {ru(m['frame_meas'], 2)} мкс", color=RED, fs=7)
    ax.set_xlim(lo, hi)
    ax.set_ylim(-2.35, 2.05)
    style(ax, "t, мкс (отсчёт от стартового фронта; пунктир - границы битов)")
    ax.set_title(f"Кадр символа 'A' (0x41) на линии PA9, 2400 бит/с: измеренная длительность бита "
                 f"Tбит = {ru(m['tb_meas'], 3)} мкс", fontsize=7.5, loc="left")
    ax.text(-0.75 * tb, 0.0, "0", fontsize=6, color=GREY, va="center")
    ax.text(-0.75 * tb, 1.0, "1", fontsize=6, color=GREY, va="center")
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, "usart_frame_A_2400.png"), dpi=250)
    plt.close(fig)


# ------------------------------------------------------------------ 2. несовпадение скоростей
def sampling_panel(ax, edges, t0, tb_rx, n_bits, title, color, true_byte, rx_byte, rx_flags, who_rx, who_tx, tb_tx):
    """Линия edges, приёмник с битом tb_rx стартует в t0: границы битов приёмника, три выборки, результат."""
    rel = [[t - t0, v] for t, v in edges]
    lo, hi = -0.6 * tb_rx, (n_bits + 0.3) * tb_rx
    xs, ys = wave(rel, lo, hi)
    ax.plot(xs, ys, color=color, lw=1.3)
    for i in range(n_bits + 1):
        ax.axvline(i * tb_rx, color="#bbbbbb", lw=0.5, ls=":", ymin=0.12, ymax=0.75)
    got = []
    for i in range(n_bits):
        smp = [level_at(rel, (i + k / 16) * tb_rx) for k in (7, 8, 9)]
        for k, s in zip((7, 8, 9), smp):
            ax.plot([(i + k / 16) * tb_rx], [s], marker="v" if s else "^", ms=3.2, color="black", zorder=5,
                    clip_on=False)
        maj = 1 if sum(smp) >= 2 else 0
        got.append(maj)
        lab = "ст" if i == 0 else ("стоп" if i == 9 else f"D{i - 1}")
        ax.text((i + 0.5) * tb_rx, 1.55, lab, ha="center", fontsize=5.8, color=GREY)
        ax.text((i + 0.5) * tb_rx, 1.27, str(maj), ha="center", fontsize=7.5, fontweight="bold",
                color=GREEN if sum(smp) in (0, 3) else RED)
    ax.text(lo, 1.27, "принято:", ha="left", fontsize=6, color="black")
    for i, (lab, b) in enumerate(zip(LABELS, bits_of(true_byte))):
        if (i + 1) * tb_tx > hi:
            break
        x = (i + 0.5) * tb_tx
        ax.axvline(i * tb_tx, color=color, lw=0.4, ls="-", ymin=0.28, ymax=0.34)
        ax.text(x, -0.08, f"{lab}={b}", ha="center", va="top", fontsize=4.6, color=color)
    ax.text(hi, -0.08, "биты кадра\nпередатчика", ha="right", va="top", fontsize=5.2, color=color)
    ax.text(lo, -0.55, f"передавал {who_tx}: 0x{true_byte:02X}   |   принял {who_rx}: 0x{rx_byte:02X} {rx_flags}",
            fontsize=6.8, color=RED, ha="left", va="top")
    ax.set_xlim(lo, hi)
    ax.set_ylim(-0.95, 1.9)
    style(ax, f"t, мкс (границы битов приёмника: {ru(tb_rx, 1)} мкс; ▼▲ - выборки 7/16, 8/16, 9/16 бита; "
              f"красные цифры - выборки не совпали)")
    ax.set_title(title, fontsize=7.3, loc="left")


def plot_mismatch(R):
    d = R["scenarios"]["diag_x2"]
    # а) МК (2400) принимает 'A' от терминала (4800)
    f = next(x for x in d["rx_frames"] if not x.get("false_start") and x["byte"] == 0xF0)
    ph = next(p for p in d["phases"] if p["name"] == "A")
    tb_mcu = d["tb_us"]
    # б) терминал (4800) принимает первый символ строки запуска МК (2400)
    st = next(p for p in d["phases"] if p["name"] == "start")
    fe = d["tx_frames"][0]
    tb_t = 1e6 / d["term_baud"]
    fig, axs = plt.subplots(2, 1, figsize=(6.4, 4.6))
    flags_a = ("(NE = 1)" if f["ne"] else "") + (" (FE = 1)" if f["fe"] else "")
    sampling_panel(axs[0], d["rx_edges"], f["t0"], tb_mcu, 10,
                   f"а) PA10: терминал передаёт 'A' на 4800 бит/с, приёмник МК выбирает биты с шагом 2400 бит/с",
                   RED, 0x41, f["byte"], flags_a, "МК", "терминал", tb_t)
    t_term = st["frames"][0]
    flags_b = "(FE = 1)" if t_term["fe"] else ""
    sampling_panel(axs[1], d["tx_edges"], fe[0], tb_t, 10,
                   "б) PA9: МК передаёт 'P' (0x50) на 2400 бит/с, терминал выбирает биты с шагом 4800 бит/с",
                   BLUE, fe[2], t_term["byte"], flags_b, "терминал", "МК", tb_mcu)
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, "usart_mismatch.png"), dpi=250)
    plt.close(fig)


# ------------------------------------------------------------------ 3. начало строки запуска
def plot_start(R):
    d = R["scenarios"]["v01"]
    tb = d["tb_us"]
    fr = d["tx_frames"][:3]
    t0 = fr[0][0]
    hi = 3 * 10 * tb + 0.6 * tb
    rel = [[t - t0, v] for t, v in d["tx_edges"]]
    fig, ax = plt.subplots(figsize=(6.4, 2.2))
    xs, ys = wave(rel, -0.6 * tb, hi)
    ax.plot(xs, ys, color=BLUE, lw=1.1)
    for k, (a, b, byte) in enumerate(fr):
        x0 = (a - t0)
        ax.axvline(x0, color=RED, lw=0.7, ls="--", ymin=0.1, ymax=0.9)
        ax.text(x0 + 5 * tb, 1.42, f"'{chr(byte)}' (0x{byte:02X})", ha="center", fontsize=8, fontweight="bold")
        ax.text(x0 + 0.5 * tb, 1.14, "ст", ha="center", fontsize=5.5, color=RED)
        ax.text(x0 + 9.5 * tb, 1.14, "стоп", ha="center", fontsize=5.5, color=RED)
        arrow(ax, x0, x0 + 10 * tb, -0.25, f"кадр {ru((b - a) / 1000, 3)} мс", color=GREEN, fs=6.5)
        bits = bits_of(byte)
        for i, bt in enumerate(bits):
            ax.text(x0 + (i + 0.5) * tb, 0.5, str(bt), ha="center", va="center", fontsize=5, color=GREY)
    ax.axvline(30 * tb, color=RED, lw=0.7, ls="--", ymin=0.1, ymax=0.9)
    ax.set_xlim(-0.6 * tb, hi)
    ax.set_ylim(-0.7, 1.85)
    style(ax, "t, мкс (от начала передачи; серые цифры - значения битов кадра: старт, D0..D7, стоп)")
    ax.set_title("Начало строки запуска 'PR4-01 STM32 READY' на линии PA9, 2400 бит/с: первые три символа",
                 fontsize=7.5, loc="left")
    fig.tight_layout()
    fig.savefig(os.path.join(SIM, "usart_start_2400.png"), dpi=250)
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

    b = S["base"]
    window("term_base_9600.png", "9600 бод, 8N1",
           render(full("base", ["start", "hello", "a1", "a2"])),
           f"Ввод с клавиатуры терминала: Hello, A, A.   Светодиод PA1 по ходу ввода: {led('base')} (после 'A' переключается)",
           "модель Virtual Terminal, вывод эмулятора", lines=3)
    window("term_v01_2400.png", "2400 бод, 8N1",
           render(full("v01", ["start", "hello", "a1", "a2"])),
           f"Ввод с клавиатуры терминала: Hello, A, A.   Светодиод PA1 по ходу ввода: {led('v01')} (после 'A' переключается)",
           "модель Virtual Terminal, вывод эмулятора", lines=3)
    d = S["diag_x2"]
    wrong = full("diag_x2", ["start", "A", "Hello", "A2"])
    wtxt = render(wrong).replace("\n", "↵\n")
    # длинные строки переносим по 56 символов
    lines_ = []
    for ln in wtxt.split("\n"):
        while len(ln) > 56:
            lines_.append(ln[:56])
            ln = ln[56:]
        lines_.append(ln)
    window("term_diag_4800.png", "4800 бод, 8N1 (МК: 2400)", "\n".join(lines_[:3]),
           "Терминал на 4800 бит/с при МК на 2400 бит/с: строка запуска искажена, эхо на ввод 'A', 'Hello', 'A' отсутствует",
           "модель Virtual Terminal, вывод эмулятора", lines=3)
    fix = full("diag_x2", ["fix_A", "fix_Hello"])
    window("term_fixed_2400.png", "2400 бод, 8N1",
           render(fix), "После восстановления скорости терминала 2400 бит/с: ввод A, Hello - эхо верное",
           "модель Virtual Terminal, вывод эмулятора", lines=2)


def main():
    R = json.load(open(os.path.join(SIM, "results.json"), encoding="utf-8"))
    plot_frame_a(R)
    plot_mismatch(R)
    plot_start(R)
    plot_windows(R)
    print("диаграммы построены")


if __name__ == "__main__":
    main()
