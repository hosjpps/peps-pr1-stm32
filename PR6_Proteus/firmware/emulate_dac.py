"""
Проверка прошивок ПР6 (R-2R, STM32F103C8) без Proteus: ядро Cortex-M3 эмулируется Unicorn, периферия RCC,
GPIOA, TIM2 и NVIC — программные модели. Программа (реальный машинный код из .elf) выполняется до
бесконечного цикла main(); затем для пилы моделируется ход времени: событие обновления TIM2 происходит
каждые (PSC+1)(ARR+1)/f_TIM2 секунд (PSC, ARR и частота — из регистров модели), при разрешённых UIE, ISER и
PRIMASK на эмуляторе выполняется настоящий TIM2_IRQHandler. Журнал кода PA7…PA0 (аналог Logic Analyzer)
пишется в момент записи в GPIOA->BSRR.

Запуск:  uv run --with unicorn --with pyelftools python emulate_dac.py
Результаты: ../sim/results.json, ../sim/run.log
"""
import json
import os
import re
import subprocess
import sys

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_PRIMASK,
                               UC_CPU_ARM_CORTEX_M3)

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
BUILD = os.path.join(HERE, "build")
OBJDUMP = os.path.expanduser("~/tools/armgcc/pkg/Payload/bin/arm-none-eabi-objdump")

FLASH, RAM = 0x08000000, 0x20000000
RCC_B, GPIOA_B, TIM2_B, NVIC_B = 0x40021000, 0x40010800, 0x40000000, 0xE000E000
TRAMP = FLASH + 0xFF00           # адрес «возврата из прерывания» (EXC_RETURN в модели)
TIM2_IRQ = 28
ISR_ENTRY_CYCLES = 12            # вход в прерывание Cortex-M3
F_HZ = 8_000_000
N_EVENTS = 1600                  # > 6·256: шесть переходов 255 -> 0 дают пять полных периодов
VARIANT_CODES = (95, 152, 226)
BASE_CODES = (0, 64, 128, 192, 255)


class Regs:
    def __init__(self, init=None):
        self.r = dict(init or {})

    def read(self, uc, off, size, _):
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        self.r[off] = value


class Rcc(Regs):
    """CFGR.SWS всегда отражает выбранный источник SW (переключение мгновенное)."""

    def read(self, uc, off, size, _):
        v = self.r.get(off, 0)
        if off == 0x04:
            v = (v & ~0xC) | ((v & 3) << 2)
        return v


class Gpio(Regs):
    """CRL 0x00, ODR 0x0C, BSRR 0x10. Вывод управляет линией, если MODE != 0 и CNF = 00 (push-pull)."""

    def __init__(self, clock):
        super().__init__({0x00: 0x44444444, 0x04: 0x44444444, 0x0C: 0})
        self.clock = clock
        self.writes = []                       # (число команд с начала прогона, байт PA7…PA0 на линиях)

    def write(self, uc, off, size, value, _):
        if off == 0x10:                        # BSRR: 1 в старших 16 битах сбрасывает, в младших — устанавливает
            odr = self.r[0x0C] & ~(value >> 16) & 0xFFFF
            self.r[0x0C] = (odr | (value & 0xFFFF)) & 0xFFFF   # установка приоритетнее сброса
            self.writes.append((self.clock[0], self.pad_byte()))
        else:
            self.r[off] = value
            if off == 0x0C:
                self.writes.append((self.clock[0], self.pad_byte()))

    def pad_bit(self, i):
        nib = (self.r[0x00] >> (4 * i)) & 0xF
        if (nib & 3) == 0 or (nib >> 2) != 0:
            return None                        # вход или альтернативная функция
        return (self.r[0x0C] >> i) & 1

    def pad_byte(self):
        return sum(((self.pad_bit(i) or 0) << i) for i in range(8))


class Tim2:
    """CR1 0x00, DIER 0x0C, SR 0x10, EGR 0x14, CNT 0x24, PSC 0x28, ARR 0x2C."""

    def __init__(self):
        self.r = {}

    def read(self, uc, off, size, _):
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        if off == 0x10:                       # SR: флаги сбрасываются записью 0
            self.r[0x10] = self.r.get(0x10, 0) & value
        elif off == 0x14:                     # EGR: UG обнуляет CNT и устанавливает UIF
            if value & 1:
                self.r[0x24] = 0
                self.r[0x10] = self.r.get(0x10, 0) | 1
            self.r[0x14] = 0
        else:
            self.r[off] = value


class Nvic:
    def __init__(self):
        self.iser = 0

    def read(self, uc, off, size, _):
        return self.iser if off in (0x100, 0x180) else 0

    def write(self, uc, off, size, value, _):
        if off == 0x100:
            self.iser |= value
        elif off == 0x180:
            self.iser &= ~value


def load(elf):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M3)
    uc.mem_map(FLASH, 64 * 1024)
    uc.mem_map(RAM, 20 * 1024)
    syms = {}
    with open(elf, "rb") as f:
        e = ELFFile(f)
        for seg in e.iter_segments():
            if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]:
                uc.mem_write(seg["p_paddr"], seg.data())
        for s in e.get_section_by_name(".symtab").iter_symbols():
            syms[s.name] = s["st_value"]
    sp, reset = (int.from_bytes(uc.mem_read(FLASH + i, 4), "little") for i in (0, 4))
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_PC, reset)
    return uc, syms


def main_loop_address(elf):
    """Адрес команды `b.n` — последней в main(): бесконечный цикл while (1) { }."""
    out = subprocess.run([OBJDUMP, "-d", elf], capture_output=True, text=True).stdout
    body = re.search(r"<main>:\n(.*?)\n\n", out, re.S).group(1)
    addrs = re.findall(r"^\s*([0-9a-f]+):\s+[0-9a-f]{4}\s+b\.n\s", body, re.M)
    return int(addrs[-1], 16)


def run_case(elf, ramp):
    uc, syms = load(elf)
    clock = [0]
    rcc, gpioa, tim, nvic = Rcc({0x00: 0x83}), Gpio(clock), Tim2(), Nvic()
    for base, dev in ((RCC_B, rcc), (GPIOA_B, gpioa), (TIM2_B, tim), (NVIC_B, nvic)):
        uc.mmio_map(base, 0x1000, dev.read, None, dev.write, None)
    loop = main_loop_address(elf)

    def on_code(u, a, s, d):
        if a == loop:
            u.emu_stop()
        clock[0] += 1

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.emu_start(uc.reg_read(UC_ARM_REG_PC) | 1, 0xFFFFFFFF, count=2_000_000)
    assert uc.reg_read(UC_ARM_REG_PC) == loop, "программа не дошла до цикла while (1)"

    res = dict(crl=gpioa.r[0x00], odr=gpioa.r[0x0C] & 0xFF, pad=gpioa.pad_byte(),
               pad_none=[i for i in range(8) if gpioa.pad_bit(i) is None],
               cr1=tim.r.get(0x00, 0), dier=tim.r.get(0x0C, 0), sr=tim.r.get(0x10, 0),
               psc=tim.r.get(0x28, 0), arr=tim.r.get(0x2C, 0), iser28=(nvic.iser >> TIM2_IRQ) & 1,
               apb2enr=rcc.r.get(0x18, 0), apb1enr=rcc.r.get(0x1C, 0), cfgr=rcc.r.get(0x04, 0),
               primask=uc.reg_read(UC_ARM_REG_PRIMASK), init_writes=[w[1] for w in gpioa.writes])
    if not ramp:
        return res

    handler = syms["TIM2_IRQHandler"] | 1
    f_tim = F_HZ * (1 if ((res["cfgr"] >> 8) & 7) < 4 else 2)
    t_step_us = (res["psc"] + 1) * (res["arr"] + 1) / f_tim * 1e6
    assert res["cr1"] & 1 and res["dier"] & 1 and res["iser28"] and res["primask"] == 0
    journal = [(0.0, gpioa.writes[-1][1])]       # код после инициализации, момент запуска таймера
    n0 = len(gpioa.writes)
    for k in range(1, N_EVENTS + 1):
        t_event = t_step_us * k
        tim.r[0x10] = tim.r.get(0x10, 0) | 1     # событие обновления: UIF = 1
        saved = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(13)] + [uc.reg_read(UC_ARM_REG_SP),
                                                                       uc.reg_read(UC_ARM_REG_LR)]
        clock[0] = 0
        uc.reg_write(UC_ARM_REG_LR, TRAMP | 1)
        uc.emu_start(handler, TRAMP, count=2000)
        for i in range(13):
            uc.reg_write(UC_ARM_REG_R0 + i, saved[i])
        uc.reg_write(UC_ARM_REG_SP, saved[13])
        uc.reg_write(UC_ARM_REG_LR, saved[14])
        n_cmd, code = gpioa.writes[-1]
        journal.append((t_event + (ISR_ENTRY_CYCLES + n_cmd) / f_tim * 1e6, code))
    res.update(f_tim=f_tim, t_step_us=t_step_us, journal=journal, bsrr_per_event=(len(gpioa.writes) - n0) / N_EVENTS,
               dac_code_final=uc.mem_read(syms["dac_code"], 1)[0], uif_final=tim.r.get(0x10, 0) & 1)
    return res


def main():
    os.makedirs(SIM, exist_ok=True)
    out, ok = [], True

    def expect(msg, cond):
        nonlocal ok
        out.append(f"  [{'OK' if cond else 'FAIL'}] {msg}")
        ok &= bool(cond)

    res = {"static": {}, "ramp": None}
    out.append("=== постоянные коды (RUN_RAMP = 0) ===")
    for c in BASE_CODES + VARIANT_CODES:
        r = run_case(os.path.join(BUILD, f"PR6_code{c:03d}.elf"), False)
        res["static"][c] = {k: r[k] for k in ("crl", "odr", "pad", "init_writes", "pad_none", "apb2enr")}
        out.append(f"код {c:3d}: GPIOA->CRL = 0x{r['crl']:08X}, ODR[7:0] = 0x{r['odr']:02X}, "
                   f"линии PA7…PA0 = {r['pad']:08b}, записей в BSRR: {len(r['init_writes'])}")
        expect(f"код {c}: CRL = 0x22222222, GPIOA включён (APB2ENR.IOPAEN), выданный байт на PA7…PA0 = {c} "
               f"({c:08b}), все 8 линий — выходы",
               r["crl"] == 0x22222222 and r["apb2enr"] & 4 and r["pad"] == c and not r["pad_none"]
               and r["init_writes"] == [0, c])

    out.append("=== пила (RUN_RAMP = 1, STEP_MS = 1) ===")
    r = run_case(os.path.join(BUILD, "PR6_ramp_1ms.elf"), True)
    res["ramp"] = r
    j = r["journal"]
    out.append(f"PSC = {r['psc']}, ARR = {r['arr']}, TIM2CLK = {r['f_tim'] / 1e6:.0f} МГц, CR1 = 0x{r['cr1']:04X}, "
               f"DIER = 0x{r['dier']:04X}, ISER[28] = {r['iser28']}, PRIMASK = {r['primask']}, "
               f"SR после инициализации = 0x{r['sr']:04X}; CRL = 0x{r['crl']:08X}")
    out.append(f"шаг события обновления: (PSC+1)(ARR+1)/f = {r['t_step_us'] / 1000:.6f} мс; прерываний выполнено: "
               f"{N_EVENTS}, записей в BSRR за прерывание: {r['bsrr_per_event']:.0f}; журнал: {len(j)} точек")
    expect("пила: CRL = 0x22222222, PSC = 7999, ARR = 0, CEN = 1, UIE = 1, NVIC разрешён, PRIMASK = 0, UIF очищен после UG",
           (r["crl"], r["psc"], r["arr"], r["cr1"] & 1, r["dier"] & 1, r["iser28"], r["primask"], r["sr"]) ==
           (0x22222222, 7999, 0, 1, 1, 1, 0, 0))
    expect("пила: до запуска таймера на линиях код 0 (две записи в BSRR: R2R_Init и R2R_Write(0)), затем 1, 2, … "
           "(каждое прерывание — ровно одна запись в BSRR)",
           j[0][1] == 0 and r["init_writes"] == [0, 0] and r["bsrr_per_event"] == 1)
    expect("пила: код k-го отсчёта равен k mod 256 (в том числе переход 255 → 0 за счёт переполнения uint8_t)",
           all(c == k % 256 for k, (_, c) in enumerate(j)))
    steps = [b[0] - a[0] for a, b in zip(j[1:], j[2:])]          # первая ступень отсчитывается от запуска таймера
    expect(f"пила: шаг между ступенями равен 1,000 мс (все {len(steps)} интервалов между прерываниями, разброс < 1 нс; "
           f"min {min(steps) / 1000:.6f}, max {max(steps) / 1000:.6f} мс)",
           all(abs(s - 1000.0) < 1e-3 for s in steps))
    zero_t = [t for k, (t, c) in enumerate(j) if k > 0 and c == 0 and j[k - 1][1] == 255]
    periods = [(b - a) / 1000 for a, b in zip(zero_t, zero_t[1:])]
    mean = sum(periods) / len(periods)
    dT = abs(mean - 256.0) / 256.0 * 100
    out.append(f"переходы 255 -> 0 в моменты, мс: {', '.join(f'{t / 1000:.3f}' for t in zero_t)}")
    out.append(f"периоды, мс: {', '.join(f'{p:.6f}' for p in periods)}; среднее = {mean:.6f} мс; δT = {dT:.6f} %")
    expect(f"пила: {len(zero_t)} переходов 255 → 0, т.е. {len(periods)} полных периодов (≥ 5), каждый 256,000 мс (256·Tш)",
           len(periods) >= 5 and all(abs(p - 256.0) < 1e-6 for p in periods))
    expect("пила: среднее Tизм = 256 мс, относительное отклонение δT < 1e-6 %", abs(mean - 256.0) < 1e-6 and dT < 1e-6)
    expect(f"пила: переменная dac_code в ОЗУ после {N_EVENTS} событий = {N_EVENTS % 256} (= {N_EVENTS} mod 256)",
           r["dac_code_final"] == N_EVENTS % 256)
    res["ramp_periods_ms"] = periods
    res["ramp_zero_times_ms"] = [t / 1000 for t in zero_t]
    out.append("ИТОГ: " + ("все проверки пройдены" if ok else "ЕСТЬ ОШИБКИ"))

    text = "\n".join(out)
    print(text)
    with open(os.path.join(SIM, "run.log"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    with open(os.path.join(SIM, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
