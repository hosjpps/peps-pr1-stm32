"""
Расчётная модель матрицы R-2R (узловой анализ, метод узловых потенциалов).

Узлы N0…N7 — точки подключения разрядов D0…D7; выход — узел N7 (разряд D7). Элементы:
  – ветвь разряда k: источник уровня (UH или 0 В) с выходным сопротивлением r_out + резистор 2R до узла Nk;
  – последовательный резистор Rs[k] (номинально R) между узлами N(k-1) и Nk, k = 1…7;
  – завершающий резистор 2R от узла N0 к общему проводу;
  – нагрузка r_load от выхода к общему проводу (None — только высокоомный вольтметр).
Система G·V = I решается numpy.linalg.solve. Модель идеализирует вывод порта источником с постоянным
выходным сопротивлением (значение r_out — допущение, а не измерение) и не учитывает допуски резисторов,
температуру и входной ток прибора.
"""
import numpy as np

R = 10_000.0
R2 = 2 * R
N = 8


def solve(code, uh, r_out=0.0, r_series=None, r_term=R2, r_load=None, r_leg=None, driven=None, weights_perm=None):
    """Напряжения узлов N0…N7 для кода на линиях D7…D0.

    r_series: {k: сопротивление между N(k-1) и Nk}; r_term: завершающее сопротивление (None — отключено);
    r_leg: {k: сопротивление ветви разряда k вместо 2R}; driven: множество разрядов, управляемых портом
    (остальные — входы, ветвь разомкнута); weights_perm: {k: j} — разряд k цифрового кода подключён к узлу j.
    """
    rs = {k: R for k in range(1, N)}
    rs.update(r_series or {})
    G = np.zeros((N, N))
    I = np.zeros(N)
    for k in range(1, N):                                    # последовательные резисторы
        g = 1.0 / rs[k]
        G[k - 1, k - 1] += g
        G[k, k] += g
        G[k - 1, k] -= g
        G[k, k - 1] -= g
    if r_term is not None:                                   # завершающий 2R: N0 — GND
        G[0, 0] += 1.0 / r_term
    if r_load is not None:                                   # нагрузка выхода
        G[N - 1, N - 1] += 1.0 / r_load
    for bit in range(N):                                     # ветви разрядов
        if driven is not None and bit not in driven:
            continue
        node = bit if weights_perm is None else weights_perm[bit]
        g = 1.0 / ((r_leg or {}).get(bit, R2) + r_out)
        G[node, node] += g
        I[node] += g * (uh if (code >> bit) & 1 else 0.0)
    return np.linalg.solve(G, I)


def vout(code, uh, **kw):
    return float(solve(code, uh, **kw)[N - 1])


def ideal(code, uh):
    return uh * code / 256.0


def curve(uh, **kw):
    return np.array([vout(c, uh, **kw) for c in range(256)])


def thevenin_r(r_term=R2, r_series=None, r_out=0.0):
    """Выходное сопротивление матрицы со стороны N7 (источники разрядов закорочены на общий провод)."""
    rs = {k: R for k in range(1, N)}
    rs.update(r_series or {})
    # узлы N0…N7, единичный ток в N7 при закороченных (через 2R + r_out) источниках: сопротивление отклика
    G = np.zeros((N, N))
    for k in range(1, N):
        g = 1.0 / rs[k]
        G[k - 1, k - 1] += g
        G[k, k] += g
        G[k - 1, k] -= g
        G[k, k - 1] -= g
    if r_term is not None:
        G[0, 0] += 1.0 / r_term
    for bit in range(N):
        G[bit, bit] += 1.0 / (R2 + r_out)
    I = np.zeros(N)
    I[N - 1] = 1.0
    return float(np.linalg.solve(G, I)[N - 1])


if __name__ == "__main__":
    uh = 3.3
    for c in (0, 1, 64, 128, 255):
        print(c, vout(c, uh), ideal(c, uh), vout(c, uh, r_out=30))
    print("Rout", thevenin_r())
    q = uh / 256
    for k in range(1, 8):
        cv = curve(uh, r_series={k: R2})
        err = (cv - np.arange(256) * q) / q
        dnl = np.diff(cv) / q - 1
        print(k, "max|INL| LSB", abs(err).max(), "at", abs(err).argmax(), "min DNL", dnl.min(), "at", dnl.argmin(),
              "nonmono", int((np.diff(cv) < 0).sum()), "FS", cv[255] / uh * 256)
