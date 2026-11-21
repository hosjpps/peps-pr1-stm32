"""Схемы ЛР № 3 для STM32F100RBT6 (LQFP64): лист 1 — генератор логических уровней S1 на PA0 и светодиод на PA1 (задания 3–4);
лист 2 — генераторы S1–S4 на PB8–PB11 и семисегментный индикатор (сегменты a–g — PA0–PA6, катоды — PC0, PC1).
Генератор показан эквивалентным трёхпозиционным переключателем (1 — +3,3 В, Z — разомкнут, 0 — GND); внутреннее
устройство модуля стенда не известно, схема отражает только заданные в методичке три состояния.
Запуск: python3 draw.py -> lab3_led.png/pdf, lab3_7seg.png/pdf, проверка списка цепей."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../tools"))
import schem  # noqa: E402
from matplotlib.patches import Circle  # noqa: E402

schem.PITCH = 7.0
G = schem.GREEN
SEG = "abcdefg"
SUPPLY_TOP = [(1, "VBAT"), (13, "VDDA"), (19, "VDD"), (32, "VDD"), (48, "VDD"), (64, "VDD")]
SUPPLY_BOT = [(12, "VSSA"), (18, "VSS"), (31, "VSS"), (47, "VSS"), (63, "VSS")]


def wire(ax, *p):
    ax.plot([q[0] for q in p], [q[1] for q in p], color=G, lw=0.6)


def dot(ax, x, y):
    ax.plot([x], [y], "o", color=G, ms=2.2)


def gen(s, ref, gx, gy, net):
    """Трёхпозиционный переключатель: ось (общий вывод) в точке (gx, gy), контакты слева: 1 — сверху, Z — в центре, 0 — снизу."""
    ax = s.ax
    cx = gx - 12
    for dy in (-6, 0, 6):
        ax.add_patch(Circle((cx, gy + dy), 0.9, fc="white", ec=schem.COLOR, lw=0.6))
    ax.plot([gx, cx + 1.6], [gy, gy], color=schem.COLOR, lw=0.8)               # подвижный контакт, показан в положении Z (ни с чем не соединён)
    dot(ax, gx, gy)
    wire(ax, (cx, gy - 6.9), (cx, gy - 9.0))
    s._sym("+3V3", cx, gy - 9.0, "t")
    wire(ax, (cx, gy + 6.9), (cx, gy + 9.0))
    s._sym("GND", cx, gy + 9.0, "b")
    for dy, t in ((-6, "1"), (0, "Z"), (6, "0")):
        ax.text(cx - 2.0, gy + dy, t, fontsize=5.5, ha="right", va="center")
    ax.text(gx - 7, gy - 3.6, ref, fontsize=6, ha="center", va="bottom")
    s.parts[ref] = {1: ("SW", net), 2: ("SW", "+3V3"), 3: ("SW", "GND")}


def supply(s, ic_x, ic_y, ic_w, ic_h):
    ax = s.ax
    xs_top = [ic_x + ic_w * (i + 1) / (len(SUPPLY_TOP) + 1) for i in range(len(SUPPLY_TOP))]
    wire(ax, (xs_top[0], ic_y - 4), (xs_top[-1], ic_y - 4))
    for x in xs_top[1:-1]:
        dot(ax, x, ic_y - 4)
    xs_bot = [ic_x + ic_w * (i + 1) / 7 for i in range(6)]
    wire(ax, (xs_bot[0], ic_y + ic_h + 4), (xs_bot[-1], ic_y + ic_h + 4))
    for x in xs_bot[1:-1]:
        dot(ax, x, ic_y + ic_h + 4)


def top_bottom():
    top = [(n, nm, "+3V3" if i == 3 else "~+3V3") for i, (n, nm) in enumerate(SUPPLY_TOP)]
    bot = [(60, "BOOT0", "~GND")] + [(n, nm, "GND" if i == 2 else "~GND") for i, (n, nm) in enumerate(SUPPLY_BOT)]
    return top, bot


def pwr_nets():
    return ({"DD1/1", "DD1/13", "DD1/19", "DD1/32", "DD1/48", "DD1/64"},
            {"DD1/60", "DD1/12", "DD1/18", "DD1/31", "DD1/47", "DD1/63"})


# ============================================================ лист 1: светодиод и один генератор
def sheet_led():
    s = schem.Sheet(170, 100, title="Опыт со светодиодом: генератор S1 на PA0, светодиод на PA1\nСхема электрическая принципиальная",
                    code="ЛР3.ПЭПС.001 Э3", author="Васин С.А.", group="ЭФБО-17-24")
    ax = s.ax
    IC_X, IC_Y, IC_W, PAD = 64, 20, 32, 14
    top, bot = top_bottom()
    s.ic("DD1", "STM32F100RBT6 (LQFP64)", IC_X, IC_Y, IC_W, left=[(14, "PA0", "~PA0")], right=[(15, "PA1", "~PA1")],
         top=top, bottom=bot, pad=PAD)
    ic_h = 2 * PAD
    supply(s, IC_X, IC_Y, IC_W, ic_h)
    y = IC_Y + PAD
    gen(s, "S1", 28, y, "PA0")
    wire(ax, (28, y), (IC_X - 4, y))
    s.part("R1", "R", 104, y, "330 Ом", ("~PA1", "~LED_A"), orient="h")
    wire(ax, (IC_X + IC_W + 4, y), (104, y))
    wire(ax, (124, y), (136, y))
    s.part("HL1", "LED", 136, y, "светодиод", ("~LED_A", "GND"), orient="v", lab="r")
    s.text(100, y + 26, "PA1 = 1 — светодиод горит", size=5.5)
    s.text(12, 70, "PA0 — вход (опыт 1: с подтяжкой вверх; опыт 2: плавающий), PA1 — выход push-pull. Общая точка — GND стенда.", size=4.8)
    s.text(12, 74, "Показаны используемые выводы DD1; блокировочные конденсаторы и цепь сброса стенда не показаны.", size=4.8)
    vdd, vss = pwr_nets()
    ok = s.check_nets({
        "PA0": {"DD1/14", "S1/1"},
        "PA1": {"DD1/15", "R1/1"},
        "LED_A": {"R1/2", "HL1/1"},
        "+3V3": vdd | {"S1/2"},
        "GND": vss | {"S1/3", "HL1/2"},
    })
    s.save(os.path.join(HERE, "lab3_led.png"), os.path.join(HERE, "lab3_led.pdf"))
    return ok


# ============================================================ лист 2: S1–S4 и индикатор
def sheet_7seg():
    s = schem.Sheet(182, 172, title="Генераторы S1–S4 и семисегментный индикатор: код S4..S1 в десятичном виде\nСхема электрическая принципиальная",
                    code="ЛР3.ПЭПС.002 Э3", author="Васин С.А.", group="ЭФБО-17-24")
    ax = s.ax
    IC_X, IC_Y, IC_W = 66, 18, 28
    PB = [(61, "PB8"), (62, "PB9"), (29, "PB10"), (30, "PB11")]
    PA = [14, 15, 16, 17, 20, 21, 22]
    top, bot = top_bottom()
    right = [(p, f"PA{i}", f"~PA{i}") for i, p in enumerate(PA)] + [(8, "PC0", "PC0"), (9, "PC1", "PC1")]
    s.ic("DD1", "STM32F100RBT6 (LQFP64)", IC_X, IC_Y, IC_W,
         left=[(n, nm, f"~{nm}") for n, nm in PB], right=right, top=top, bottom=bot, pad=8)
    ic_h = (len(right) - 1) * 7 + 16
    supply(s, IC_X, IC_Y, IC_W, ic_h)
    # генераторы S1–S4 -> PB8–PB11; трассы с разными «уступами», чтобы не пересекались
    gx = 28
    gys = [20, 52, 84, 116]
    jogs = [IC_X - 4 - 8, IC_X - 4 - 24, IC_X - 4 - 18, IC_X - 4 - 12]
    for i, ((num, nm), gy, xj) in enumerate(zip(PB, gys, jogs)):
        py = IC_Y + 8 + 7 * i
        gen(s, f"S{i + 1}", gx, gy, nm)
        wire(ax, (IC_X - 4, py), (xj, py), (xj, gy), (gx, gy))
    # PA0–PA6 -> R1–R7 (330 Ом) -> сегменты a–g
    HG_X, R_X = 144, 104
    s.ic("HG1", "", HG_X, IC_Y, 28,
         left=[(i + 1, SEG[i], f"~SEG_{SEG[i].upper()}") for i in range(7)],
         bottom=[(8, "K1 ед.", "PC0"), (9, "K2 дес.", "PC1")], pad=8)
    for i in range(7):
        y = IC_Y + 8 + 7 * i
        s.part(f"R{i + 1}", "R", R_X, y, "", (f"~PA{i}", f"~SEG_{SEG[i].upper()}"), orient="h")
        wire(ax, (IC_X + IC_W + 4, y), (R_X, y))
        wire(ax, (R_X + 20, y), (HG_X - 4, y))
    s.text(R_X, IC_Y - 1.5, "R1–R7: 330 Ом", size=6)
    s.text(HG_X - 2, IC_Y + 60 + 12, "HG1: индикатор, общий катод;", size=6)
    s.text(HG_X - 2, IC_Y + 60 + 16, "используются два разряда", size=6)
    s.text(12, 136, "S1–S4 — эквивалент генераторов логических уровней (1 — +3,3 В, Z — разомкнут, 0 — GND); S1 — младший разряд кода.", size=4.8)
    s.text(12, 140, "Входы PB8–PB11 настраиваются как входы с подтяжкой вверх (CNF = 10, ODR = 1). Катоды K1, K2 соединены с PC0, PC1 одноимёнными цепями.", size=4.8)
    s.text(12, 144, "Показаны используемые выводы DD1; блокировочные конденсаторы и цепь сброса стенда не показаны; нумерация выводов HG1 условная.", size=4.8)
    vdd, vss = pwr_nets()
    exp = {
        **{f"PB{n}": {f"DD1/{p}", f"S{n - 7}/1"} for n, p in ((8, 61), (9, 62), (10, 29), (11, 30))},
        **{f"PA{i}": {f"DD1/{PA[i]}", f"R{i + 1}/1"} for i in range(7)},
        **{f"SEG_{c.upper()}": {f"R{i + 1}/2", f"HG1/{i + 1}"} for i, c in enumerate(SEG)},
        "PC0": {"DD1/8", "HG1/8"}, "PC1": {"DD1/9", "HG1/9"},
        "+3V3": vdd | {f"S{i}/2" for i in range(1, 5)},
        "GND": vss | {f"S{i}/3" for i in range(1, 5)},
    }
    ok = s.check_nets(exp)
    s.save(os.path.join(HERE, "lab3_7seg.png"), os.path.join(HERE, "lab3_7seg.pdf"))
    return ok


if __name__ == "__main__":
    a = sheet_led()
    b = sheet_7seg()
    sys.exit(0 if a and b else 1)
