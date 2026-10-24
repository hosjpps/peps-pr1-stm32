"""Расчёт режима светодиода HL1 по модели диода Шокли (замена показаний мультиметра Multisim).

Цепь: вывод P1.3 (уровень «1» = 5 В) -> R2 -> амперметр PA1 -> HL1 -> земля; вольтметр PV1 параллельно HL1.
Вольт-амперная характеристика диода: I = IS * (exp(U / (N * VT)) - 1).
Параметры IS и N подобраны так, чтобы красный светодиод давал U = 1,9 В при I = 10 мА (типичное значение).
Запуск: python3 led_model.py  - печатает результаты и пишет sim/led_model.json.
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
VT = 0.025865                      # kT/q при 300,15 К (27 °C), В
N = 2.0                            # коэффициент неидеальности диода (светодиод на GaAsP: порядка 2)
U_REF, I_REF = 1.9, 10e-3          # точка привязки: 1,9 В при 10 мА
IS = I_REF / (math.exp(U_REF / (N * VT)) - 1)
V_OUT = 5.0                        # уровень «1» на выводе порта в модели, В
R = 270.0                          # R2, Ом
R_A = 1e-9                         # внутреннее сопротивление амперметра (режим тока), Ом
R_V = 1e9                          # внутреннее сопротивление вольтметра (режим напряжения), Ом


def diode_i(u):
    return IS * (math.exp(u / (N * VT)) - 1)


def solve(v_src=V_OUT, r=R, r_a=0.0, r_v=None):
    """Напряжение на диоде из уравнения (v_src - I*(r + r_a)) = U, I = i_d(U) [+ U / r_v]. Метод бисекции."""
    lo, hi = 0.0, v_src
    for _ in range(200):
        u = (lo + hi) / 2
        i = diode_i(u) + (u / r_v if r_v else 0.0)
        if v_src - i * (r + r_a) > u:
            lo = u
        else:
            hi = u
    u = (lo + hi) / 2
    return u, (v_src - u) / (r + r_a)


def results():
    u_i, i_i = solve()                                 # идеальные приборы
    u_m, i_m = solve(r_a=R_A, r_v=R_V)                 # с учётом сопротивлений приборов Multisim
    return {
        "IS_A": IS, "N": N, "VT_V": VT, "U_ref_V": U_REF, "I_ref_A": I_REF,
        "ideal": {"U_V": u_i, "I_A": i_i, "P_R_W": i_i ** 2 * R, "P_LED_W": u_i * i_i, "P_src_W": V_OUT * i_i},
        "meters": {"U_V": u_m, "I_A": i_m, "dI_rel": (i_m - i_i) / i_i, "dU_rel": (u_m - u_i) / u_i,
                   "U_ammeter_V": i_m * R_A, "I_voltmeter_A": u_m / R_V},
        "off": {"U_V": 0.0, "I_A": 0.0},
        "sweep": {f"{v}": solve(v_src=v) for v in (3.3, 5.0)},
    }


if __name__ == "__main__":
    res = results()
    with open(os.path.join(HERE, "sim", "led_model.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))
