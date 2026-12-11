"""
Проверка прошивок ПР8 (ШИМ TIM2_CH2 на PA1, STM32F103C8) без Proteus: ядро Cortex-M3 эмулируется Unicorn,
периферия RCC, GPIOA и TIM2 — программные модели. Программа (реальный машинный код из .elf) выполняется до
бесконечного цикла main(); затем по состоянию регистров моделируется ход таймера: счётчик TIM2 тикает с периодом
(PSC+1)/f_TIM2, значения ARR и CCR2 переходят из регистров предварительной загрузки в активные на событии
обновления (ARPE, OC2PE), уровень OC2REF формируется режимом OC2M (PWM mode 1/2), полярностью CC2P и разрешением
CC2E, а на выводе PA1 виден только если GPIOA->CRL переводит его в альтернативный push-pull (нибл 0xA).
Журнал фронтов PA1 (аналог Logic Analyzer) измеряется так же, как курсорами прибора: T — между соседними
нарастающими фронтами, tвкл — от нарастающего до спадающего.

Запуск:  uv run --with unicorn --with pyelftools python emulate_pwm.py
Результаты: ../sim/results.json, ../sim/run.log
"""
import copy
import json
import os
import re
import subprocess
import sys

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M3

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
BUILD = os.path.join(HERE, "build")
OBJDUMP = os.path.expanduser("~/tools/armgcc/pkg/Payload/bin/arm-none-eabi-objdump")

FLASH, RAM = 0x08000000, 0x20000000
RCC_B, GPIOA_B, TIM2_B = 0x40021000, 0x40010800, 0x40000000
F_HSI = 8_000_000
CYC_PER_US = F_HSI // 1_000_000        # время в модели — в тактах 8 МГц (целые числа, без накопления ошибки)
N_PER = 8                              # моделируется 8 периодов; измеряются 5 полных периодов подряд
N_MEAS = 5

CR1_CEN, CR1_ARPE = 1, 0x80
CCMR1_OC2PE, CCMR1_OC2M = 1 << 11, 7 << 12
CCER_CC2E, CCER_CC2P = 1 << 4, 1 << 5


class Regs:
    def __init__(self, init=None):
        self.r = dict(init or {})

    def read(self, uc, off, size, _):
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        self.r[off] = value


class Rcc(Regs):
    """CR 0x00 (HSIRDY всегда 1), CFGR 0x04 (SWS = SW), APB1RSTR 0x10, APB2ENR 0x18, APB1ENR 0x1C."""

    def __init__(self):
        super().__init__({0x00: 0x83})
        self.tim = None

    def read(self, uc, off, size, _):
        v = self.r.get(off, 0)
        if off == 0x04:
            v = (v & ~0xC) | ((v & 3) << 2)
        return v

    def write(self, uc, off, size, value, _):
        self.r[off] = value
        if off == 0x10 and value & 1 and self.tim is not None:      # TIM2RST: сброс регистров TIM2
            self.tim.reset()

    @property
    def ioc_pa(self):
        return (self.r.get(0x18, 0) >> 2) & 1

    @property
    def tim2en(self):
        return self.r.get(0x1C, 0) & 1


class Gpio(Regs):
    """CRL 0x00, ODR 0x0C, BSRR 0x10; без тактирования (APB2ENR.IOPAEN) записи теряются."""

    def __init__(self, rcc):
        super().__init__({0x00: 0x44444444, 0x04: 0x44444444, 0x0C: 0})
        self.rcc = rcc

    def read(self, uc, off, size, _):
        return self.r.get(off, 0) if self.rcc.ioc_pa else 0

    def write(self, uc, off, size, value, _):
        if not self.rcc.ioc_pa:
            return
        if off == 0x10:
            self.r[0x0C] = ((self.r[0x0C] | (value & 0xFFFF)) & ~(value >> 16)) & 0xFFFF
        else:
            self.r[off] = value

    def pa1_mode(self):
        return (self.r[0x00] >> 4) & 0xF


class Tim2:
    """CR1 0x00, SR 0x10, EGR 0x14, CCMR1 0x18, CCER 0x20, CNT 0x24, PSC 0x28, ARR 0x2C, CCR2 0x38."""

    def __init__(self, rcc):
        self.rcc = rcc
        self.reset()

    def reset(self):
        self.r = {}
        self.arr_a = self.ccr_a = self.psc_a = 0      # активные значения (теневые регистры)
        self.cnt = 0

    def read(self, uc, off, size, _):
        return self.r.get(off, 0) if self.rcc.tim2en else 0

    def write(self, uc, off, size, value, _):
        if not self.rcc.tim2en:
            return
        if off == 0x10:                               # SR: флаги сбрасываются записью 0
            self.r[0x10] = self.r.get(0x10, 0) & value
        elif off == 0x14:                             # EGR: UG
            if value & 1:
                self.update_event()
            self.r[0x14] = 0
        else:
            self.r[off] = value
            if off == 0x2C and not self.r.get(0x00, 0) & CR1_ARPE:
                self.arr_a = value                    # ARPE = 0: ARR применяется сразу
            if off == 0x38 and not self.r.get(0x18, 0) & CCMR1_OC2PE:
                self.ccr_a = value                    # OC2PE = 0: CCR2 применяется сразу
            if off == 0x24:
                self.cnt = value

    def update_event(self):
        """Событие обновления: PSC, ARR и CCR2 из регистров предварительной загрузки в активные, CNT = 0, UIF = 1."""
        self.psc_a = self.r.get(0x28, 0)
        self.arr_a = self.r.get(0x2C, 0)
        self.ccr_a = self.r.get(0x38, 0)
        self.cnt = 0
        self.r[0x24] = 0
        self.r[0x10] = self.r.get(0x10, 0) | 1

    # --- выход ---
    def oc2ref(self):
        mode = (self.r.get(0x18, 0) >> 12) & 7
        if mode == 6:                                 # PWM mode 1: активный, пока CNT < CCR2
            return int(self.cnt < self.ccr_a)
        if mode == 7:                                 # PWM mode 2: активный, пока CNT >= CCR2
            return int(self.cnt >= self.ccr_a)
        return 0

    def tim_out(self):
        ccer = self.r.get(0x20, 0)
        if not ccer & CCER_CC2E:
            return 0
        return self.oc2ref() ^ int(bool(ccer & CCER_CC2P))


def pa1_level(gpio, tim):
    """Уровень на PA1: AF push-pull (0xA) — выход таймера; GP push-pull (0x2) — ODR; иначе вывод не управляется."""
    nib = gpio.pa1_mode()
    if nib == 0xA:
        return tim.tim_out()
    if nib == 0x2:
        return (gpio.r[0x0C] >> 1) & 1
    return None


def generate(gpio, tim, horizon_us, writes=()):
    """Журнал фронтов PA1 [(t_мкс, уровень)] от запуска счётчика. writes — [(t_мкс, смещение, значение)] записи
    в регистры TIM2 «на ходу» (применяются в границе очередного тика)."""
    gpio, tim = copy.deepcopy(gpio), copy.deepcopy(tim)
    writes = sorted(writes)
    t = 0                                              # такты 8 МГц
    edges, last = [], object()
    if not tim.r.get(0x00, 0) & CR1_CEN:
        return [(0.0, pa1_level(gpio, tim))]
    while t < horizon_us * CYC_PER_US:
        while writes and writes[0][0] * CYC_PER_US <= t:
            _, off, val = writes.pop(0)
            tim.write(None, off, 4, val, None)
        lvl = pa1_level(gpio, tim)
        if lvl != last:
            edges.append((t / CYC_PER_US, lvl))
            last = lvl
        t += tim.psc_a + 1                             # длительность тика счётчика в тактах 8 МГц
        tim.cnt += 1
        if tim.cnt > tim.arr_a:
            tim.update_event()
    return edges


def measure(edges, n=N_MEAS):
    """Логический анализатор: нарастающие фронты (кроме стартового уровня) → n полных периодов подряд."""
    rise = [e[0] for i, e in enumerate(edges) if i > 0 and e[1] == 1 and edges[i - 1][1] == 0]
    fall = [e[0] for i, e in enumerate(edges) if i > 0 and e[1] == 0 and edges[i - 1][1] == 1]
    if len(rise) < n + 1:
        return None
    T = [rise[i + 1] - rise[i] for i in range(n)]
    ton = []
    for i in range(n):
        f = [x for x in fall if x > rise[i]][0]
        ton.append(f - rise[i])
    T_m, ton_m = sum(T) / n, sum(ton) / n
    return dict(T_list=T, ton_list=ton, T=T_m, ton=ton_m, f=1e6 / T_m, D=ton_m * 100 / T_m,
                T_spread=max(T) - min(T), ton_spread=max(ton) - min(ton), n=n, rise=rise[:n + 1])


# ---------------------------------------------------------------- ядро
def load(elf):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M3)
    uc.mem_map(FLASH, 64 * 1024)
    uc.mem_map(RAM, 20 * 1024)
    with open(elf, "rb") as f:
        for seg in ELFFile(f).iter_segments():
            if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]:
                uc.mem_write(seg["p_paddr"], seg.data())
    sp, reset = (int.from_bytes(uc.mem_read(FLASH + i, 4), "little") for i in (0, 4))
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_PC, reset)
    return uc


def main_loop_address(elf):
    """Адрес команды `b.n` — последней в main(): бесконечный цикл while (1) { }."""
    out = subprocess.run([OBJDUMP, "-d", elf], capture_output=True, text=True).stdout
    body = re.search(r"<main>:\n(.*?)\n\n", out, re.S).group(1)
    return int(re.findall(r"^\s*([0-9a-f]+):\s+[0-9a-f]{4}\s+b\.n\s", body, re.M)[-1], 16)


def run_case(elf):
    uc = load(elf)
    rcc = Rcc()
    gpioa, tim = Gpio(rcc), Tim2(rcc)
    rcc.tim = tim
    for base, dev in ((RCC_B, rcc), (GPIOA_B, gpioa), (TIM2_B, tim)):
        uc.mmio_map(base, 0x1000, dev.read, None, dev.write, None)
    loop = main_loop_address(elf)
    uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: u.emu_stop() if a == loop else None)
    uc.emu_start(uc.reg_read(UC_ARM_REG_PC) | 1, 0xFFFFFFFF, count=2_000_000)
    assert uc.reg_read(UC_ARM_REG_PC) == loop, "программа не дошла до цикла while (1)"
    sysclk = F_HSI if (rcc.r.get(0x04, 0) & 3) == 0 else None
    ppre1 = (rcc.r.get(0x04, 0) >> 8) & 7
    f_tim = sysclk * (1 if ppre1 < 4 else 2)
    regs = dict(crl=gpioa.r[0x00], nib=gpioa.pa1_mode(), cr1=tim.r.get(0x00, 0), ccmr1=tim.r.get(0x18, 0),
                ccer=tim.r.get(0x20, 0), psc=tim.r.get(0x28, 0), arr=tim.r.get(0x2C, 0), ccr2=tim.r.get(0x38, 0),
                sr=tim.r.get(0x10, 0), apb1enr=rcc.r.get(0x1C, 0), apb2enr=rcc.r.get(0x18, 0),
                cfgr=rcc.r.get(0x04, 0), f_tim2=f_tim, f_cnt=f_tim / (tim.r.get(0x28, 0) + 1),
                arr_active=tim.arr_a, ccr_active=tim.ccr_a)
    return regs, gpioa, tim


def hex_bytes(name):
    with open(os.path.join(BUILD, name + ".hex"), "rb") as f:
        return f.read()


CASES = [  # (имя, частота, D, инверсия)
    ("common_1000Hz_25", 1000, 25, 0), ("common_1000Hz_50", 1000, 50, 0), ("common_1000Hz_75", 1000, 75, 0),
    ("v05_400Hz_30", 400, 30, 0), ("v05_400Hz_80", 400, 80, 0),
    ("diag_inv_400Hz_80", 400, 80, 1), ("diag_restored_400Hz_80", 400, 80, 0),
]


def main():
    os.makedirs(SIM, exist_ok=True)
    out, ok = [], True

    def expect(msg, cond):
        nonlocal ok
        out.append(f"  [{'OK' if cond else 'FAIL'}] {msg}")
        ok &= bool(cond)

    res, soc = {}, {}
    for name, f_set, d, inv in CASES:
        regs, gpioa, tim = run_case(os.path.join(BUILD, f"PR8_{name}.elf"))
        counts = 1_000_000 // f_set
        horizon = counts * N_PER
        edges = generate(gpioa, tim, horizon)
        m = measure(edges)
        res[name] = dict(f_set=f_set, d_set=d, inv=inv, nper=counts, regs=regs, meas=m, edges=edges)
        soc[name] = (gpioa, tim)
        out.append(f"=== {name}: fзад = {f_set} Гц, Dзад = {d} %, инверсия = {inv} ===")
        out.append(f"  CRL = 0x{regs['crl']:08X} (PA1 = 0x{regs['nib']:X}), PSC = {regs['psc']}, ARR = {regs['arr']}, "
                   f"CCR2 = {regs['ccr2']}, CCMR1 = 0x{regs['ccmr1']:04X}, CCER = 0x{regs['ccer']:04X}, "
                   f"CR1 = 0x{regs['cr1']:04X}, SR = 0x{regs['sr']:04X}, fCNT = {regs['f_cnt'] / 1e6:g} МГц")
        out.append(f"  T = {m['T']:.3f} мкс, tвкл = {m['ton']:.3f} мкс, fизм = {m['f']:.3f} Гц, Dизм = {m['D']:.3f} %, "
                   f"разброс T по {m['n']} периодам = {m['T_spread']:.3f} мкс")

    out.append("=== проверки ===")
    # ----- регистры и сигнал каждой сборки
    for name, f_set, d, inv in CASES:
        r, m = res[name]["regs"], res[name]["meas"]
        counts = 1_000_000 // f_set
        top, cmp_ = counts - 1, (counts * d + 50) // 100
        ccer = CCER_CC2E | (CCER_CC2P if inv else 0)
        expect(f"{name}: тактирование GPIOA и TIM2, PA1 = AF push-pull (CRL нибл 0xA), PSC = 7 (fCNT = 1 МГц), "
               f"ARR = {top}, CCR2 = {cmp_}, CCMR1 = 0x6800 (PWM mode 1, OC2PE), CCER = 0x{ccer:04X}, "
               f"CR1 = 0x0081 (ARPE, CEN), SR = 0",
               (r["apb2enr"] & 4, r["apb1enr"] & 1, r["nib"], r["psc"], r["arr"], r["ccr2"], r["ccmr1"], r["ccer"],
                r["cr1"], r["sr"]) == (4, 1, 0xA, 7, top, cmp_, 0x6800, ccer, 0x0081, 0)
               and r["f_cnt"] == 1e6 and r["arr_active"] == top and r["ccr_active"] == cmp_)
        ton_exp = (counts - cmp_) if inv else cmp_
        expect(f"{name}: T = {counts} мкс, tвкл = {ton_exp} мкс, f = {f_set} Гц, D = {ton_exp * 100 / counts:g} % "
               f"(по {m['n']} периодам, разброс T и tвкл = 0)",
               abs(m["T"] - counts) < 1e-9 and abs(m["ton"] - ton_exp) < 1e-9 and m["T_spread"] == 0
               and m["ton_spread"] == 0 and abs(m["f"] - f_set) < 1e-9)

    # ----- общая часть
    com = [res[n] for n in ("common_1000Hz_25", "common_1000Hz_50", "common_1000Hz_75")]
    expect("общая часть: TOP = 999 и COMPARE = 250, 500, 750; D = 25, 50, 75 %",
           [c["regs"]["arr"] for c in com] == [999] * 3 and [c["regs"]["ccr2"] for c in com] == [250, 500, 750]
           and [round(c["meas"]["D"], 9) for c in com] == [25, 50, 75])
    expect("общая часть: период при смене заполнения не меняется (T = 1000 мкс, f = 1000 Гц во всех трёх режимах)",
           all(c["meas"]["T"] == 1000 and c["meas"]["f"] == 1000 for c in com))

    # ----- вариант 5
    d1, d2 = res["v05_400Hz_30"], res["v05_400Hz_80"]
    nper = 1_000_000 // 400
    expect("вариант 5: NPER = 1 000 000 / 400 = 2500, TOP = 2499; NCOMPARE* = 750 и 2000 — целые, округление не "
           "нужно; Dрасч = 30 и 80 %",
           nper == 2500 and 2500 * 30 / 100 == 750 and 2500 * 80 / 100 == 2000
           and d1["regs"]["ccr2"] == 750 and d2["regs"]["ccr2"] == 2000
           and 750 * 100 / 2500 == 30 and 2000 * 100 / 2500 == 80)
    expect("вариант 5: δf = 0 и ΔD = 0 п.п. для D1 и D2 (измерение по модели идеально)",
           all(abs(c["meas"]["f"] - 400) / 400 * 100 == 0 and abs(c["meas"]["D"] - c["d_set"]) < 1e-9
               for c in (d1, d2)))
    same = ("crl", "cr1", "ccmr1", "ccer", "psc", "arr")
    expect("переход D1 → D2: PSC, ARR, CCMR1, CCER, CR1 и CRL одинаковы, меняется только CCR2 (750 → 2000); "
           "T = 2500 мкс в обоих режимах",
           all(d1["regs"][k] == d2["regs"][k] for k in same) and d1["regs"]["ccr2"] != d2["regs"]["ccr2"]
           and d1["meas"]["T"] == d2["meas"]["T"] == 2500)

    # ----- диагностика
    di, rs = res["diag_inv_400Hz_80"], res["diag_restored_400Hz_80"]
    expect("диагностика (CC2P = 1): CCER отличается от исправной сборки D2 только битом CC2P (0x0030 вместо "
           "0x0010); PSC, ARR, CCR2, CCMR1, CR1 и CRL прежние",
           di["regs"]["ccer"] ^ d2["regs"]["ccer"] == CCER_CC2P
           and all(di["regs"][k] == d2["regs"][k] for k in ("crl", "cr1", "ccmr1", "psc", "arr", "ccr2")))
    expect("диагностика: заполнение на выводе 20 % вместо 80 % (tвкл = 500 мкс), частота прежняя 400 Гц; "
           "tвкл(инверсия) + tвкл(норма) = T",
           di["meas"]["ton"] == 500 and abs(di["meas"]["D"] - 20) < 1e-9 and di["meas"]["f"] == 400
           and di["meas"]["ton"] + d2["meas"]["ton"] == di["meas"]["T"])
    expect("восстановление (CC2P = 0): .hex сборки совпадает с .hex исходного режима D2 побайтно, D = 80 %, f = 400 Гц",
           hex_bytes("PR8_diag_restored_400Hz_80") == hex_bytes("PR8_v05_400Hz_80")
           and abs(rs["meas"]["D"] - 80) < 1e-9 and rs["meas"]["f"] == 400 and rs["regs"] == d2["regs"])

    # ----- контрольные опыты модели (правка регистров после исполнения программы)
    ctl = {}
    gp, tm = soc["v05_400Hz_80"]
    g2 = copy.deepcopy(gp)
    g2.r[0x00] = (g2.r[0x00] & ~0xF0) | 0x20            # PA1 — обычный выход push-pull, ODR = 0
    e = generate(g2, tm, 2500 * 4)
    ctl["not_af"] = e
    expect("контроль модели: PA1 не в альтернативном режиме (CRL нибл 0x2) — на выводе постоянный 0, фронтов нет, "
           "хотя таймер считает", len(e) == 1 and e[0][1] == 0 and tm.r[0x00] & 1 == 1)
    t2 = copy.deepcopy(tm)
    t2.r[0x20] = 0
    e = generate(gp, t2, 2500 * 4)
    ctl["cc2e0"] = e
    expect("контроль модели: CC2E = 0 — выход таймера отключён, на PA1 постоянный 0", len(e) == 1 and e[0][1] == 0)
    t_w = 2500 * 3 + 1000
    e1 = generate(gp, tm, 2500 * 6, writes=[(t_w, 0x38, 750)])           # D2-сборка (CCR2 = 2000) → 750 на ходу, OC2PE = 1
    m1 = measure(e1, 4)
    ctl["preload_on"] = e1
    t3 = copy.deepcopy(tm)
    t3.r[0x18] = 0x6000                                                  # OC2PE = 0
    t3.write(None, 0x38, 4, 2000, None)
    e2 = generate(gp, t3, 2500 * 6, writes=[(t_w, 0x38, 750)])
    ctl["preload_off"] = e2
    ton_p = [m1["ton_list"][i] for i in range(4)]
    rises2 = [x[0] for i, x in enumerate(e2) if i > 0 and x[1] == 1 and e2[i - 1][1] == 0]
    expect("контроль preload (OC2PE = 1): запись CCR2 = 750 в середине периода не меняет текущий импульс (2000 мкс), "
           "новая ширина 750 мкс применяется со следующего периода по событию обновления",
           ton_p[:3] == [2000, 2000, 2000] and ton_p[3] == 750 and t_w % 2500 == 1000)
    expect("контроль без preload (OC2PE = 0): та же запись применяется сразу — в середине периода импульс обрывается "
           "спад происходит в момент записи (середина периода), а не по событию обновления",
           any(abs(x[0] - t_w) < 1e-9 and x[1] == 0 for x in e2))
    res["controls"] = ctl
    res["t_write_us"] = t_w
    out.append("ИТОГ: " + ("все проверки пройдены" if ok else "ЕСТЬ ОШИБКИ"))
    text = "\n".join(out)
    print(text)
    with open(os.path.join(SIM, "run.log"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    with open(os.path.join(SIM, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
