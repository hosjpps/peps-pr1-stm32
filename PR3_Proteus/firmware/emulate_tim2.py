"""
Проверка прошивок ПР3 без Proteus: ядро Cortex-M3 эмулируется Unicorn, периферия RCC, GPIOA, TIM2 и
NVIC (ISER/ICER/ISPR/ICPR/IPR) — программные модели. Программа выполняется до команды WFI, после чего
моделируется ход времени: события обновления таймера происходят каждые (PSC+1)(ARR+1)/f_TIM2 секунд
(значения PSC, ARR, частота — из регистров модели); при разрешённом UIE и TIM2_IRQn реальный машинный
код TIM2_IRQHandler выполняется на эмуляторе, состояние PA1 после него заносится в журнал фронтов.

Запуск:  uv run --with unicorn --with pyelftools python emulate_tim2.py
Результаты: ../sim/results.json, ../sim/run.log
"""
import json
import os
import re
import subprocess
import sys

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_CPU_ARM_CORTEX_M3)

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
BUILD = os.path.join(HERE, "build")
OBJDUMP = os.path.expanduser("~/tools/armgcc/pkg/Payload/bin/arm-none-eabi-objdump")

FLASH, RAM = 0x08000000, 0x20000000
RCC_B, GPIOA_B, TIM2_B, NVIC_B = 0x40021000, 0x40010800, 0x40000000, 0xE000E000
TRAMP = FLASH + 0xFF00           # адрес «возврата из прерывания» (EXC_RETURN в модели)
TIM2_IRQ = 28
ISR_ENTRY_CYCLES = 12            # вход в прерывание Cortex-M3: 12 тактов


class Regs:
    def __init__(self, init=None):
        self.r = dict(init or {})

    def read(self, uc, off, size, _):
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        self.r[off] = value


class Gpio(Regs):
    def __init__(self):
        super().__init__({0x00: 0x44444444, 0x04: 0x44444444, 0x0C: 0})

    def write(self, uc, off, size, value, _):
        if off == 0x10:
            self.r[0x0C] = (self.r[0x0C] | (value & 0xFFFF)) & ~(value >> 16) & 0xFFFF
        else:
            self.r[off] = value


class Tim2:
    """CR1 0x00, DIER 0x0C, SR 0x10, EGR 0x14, CNT 0x24, PSC 0x28, ARR 0x2C."""

    def __init__(self):
        self.r = {}
        self.cen_set = False

    def read(self, uc, off, size, _):
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        if off == 0x10:                       # SR: флаги сбрасываются записью 0
            self.r[0x10] = self.r.get(0x10, 0) & value
        elif off == 0x14:                     # EGR: UG загружает PSC/ARR, обнуляет CNT и устанавливает UIF
            if value & 1:
                self.r[0x24] = 0
                self.r[0x10] = self.r.get(0x10, 0) | 1
            self.r[0x14] = 0
        else:
            self.r[off] = value
            if off == 0x00 and value & 1:
                self.cen_set = True


class Nvic:
    def __init__(self):
        self.iser, self.ispr, self.ipr = 0, 0, {}

    def read(self, uc, off, size, _):
        if off in (0x100, 0x180):
            return self.iser
        if off in (0x200, 0x280):
            return self.ispr
        return self.ipr.get(off, 0)

    def write(self, uc, off, size, value, _):
        if off == 0x100:
            self.iser |= value
        elif off == 0x180:
            self.iser &= ~value
        elif off == 0x200:
            self.ispr |= value
        elif off == 0x280:
            self.ispr &= ~value
        elif 0x400 <= off < 0x500:
            self.ipr[off] = value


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


def wfi_address(elf):
    out = subprocess.run([OBJDUMP, "-d", elf], capture_output=True, text=True).stdout
    m = re.search(r"^\s*([0-9a-f]+):\s+bf30\s+wfi", out, re.M)
    return int(m.group(1), 16)


def run_case(name, elf, events=12):
    uc, syms = load(elf)
    rcc, gpioa, tim, nvic = Regs({0x00: 0x83}), Gpio(), Tim2(), Nvic()
    for base, dev in ((RCC_B, rcc), (GPIOA_B, gpioa), (TIM2_B, tim), (NVIC_B, nvic)):
        uc.mmio_map(base, 0x1000, dev.read, None, dev.write, None)
    wfi = wfi_address(elf)
    uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: u.emu_stop(), None, wfi, wfi)
    uc.emu_start(uc.reg_read(UC_ARM_REG_PC) | 1, 0xFFFFFFFF, count=2_000_000)
    assert uc.reg_read(UC_ARM_REG_PC) == wfi, "программа не дошла до WFI"

    handler = syms["TIM2_IRQHandler"] | 1
    psc, arr = tim.r.get(0x28, 0), tim.r.get(0x2C, 0)
    ppre1 = (rcc.r.get(0x04, 0) >> 8) & 7
    f_tim = 8_000_000 * (1 if ppre1 < 4 else 2)
    cen = tim.r.get(0x00, 0) & 1
    uie = tim.r.get(0x0C, 0) & 1
    irq_en = (nvic.iser >> TIM2_IRQ) & 1
    cfg = dict(psc=psc, arr=arr, cr1=tim.r.get(0x00, 0), dier=tim.r.get(0x0C, 0), sr_after_init=tim.r.get(0x10, 0),
               iser_bit28=irq_en, ipr_tim2=nvic.ipr.get(0x400 + TIM2_IRQ, 0), ppre1=ppre1, f_tim2_hz=f_tim,
               rcc_apb1enr=rcc.r.get(0x1C, 0), pa1_mode=(gpioa.r[0x00] >> 4) & 0xF)
    T_us = (psc + 1) * (arr + 1) / f_tim * 1e6
    edges = [(0.0, (gpioa.r[0x0C] >> 1) & 1)]           # исходное состояние PA1 в момент запуска
    isr_calls = 0
    cen_stopped_at = None
    sr_pending = tim.r.get(0x10, 0) & 1                  # UIF, оставшийся после инициализации
    t = 0.0
    if cen:
        if sr_pending and uie and irq_en:                # UIF не очищен: прерывание срабатывает сразу
            event_times = [0.0] + [T_us * k for k in range(1, events)]
        else:
            event_times = [T_us * k for k in range(1, events + 1)]
        for t in event_times:
            tim.r[0x10] = tim.r.get(0x10, 0) | 1         # событие обновления: UIF = 1
            if not (uie and irq_en):
                continue
            saved = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(13)] + [uc.reg_read(UC_ARM_REG_SP),
                                                                           uc.reg_read(UC_ARM_REG_LR)]
            uc.reg_write(UC_ARM_REG_LR, TRAMP | 1)
            uc.emu_start(handler, TRAMP, count=2000)
            isr_calls += 1
            for i in range(13):
                uc.reg_write(UC_ARM_REG_R0 + i, saved[i])
            uc.reg_write(UC_ARM_REG_SP, saved[13])
            uc.reg_write(UC_ARM_REG_LR, saved[14])
            edges.append((t + ISR_ENTRY_CYCLES / f_tim * 1e6, (gpioa.r[0x0C] >> 1) & 1))
            if not tim.r.get(0x00, 0) & 1:               # обработчик сбросил CEN: счётчик остановлен
                cen_stopped_at = t
                break
    count = int.from_bytes(uc.mem_read(syms["g_update_count"], 4), "little")
    return dict(name=name, cfg=cfg, T_calc_us=T_us, edges=edges, isr_calls=isr_calls, g_update_count=count,
                uif_final=tim.r.get(0x10, 0) & 1, pa1_final=(gpioa.r[0x0C] >> 1) & 1, cen=cen,
                cen_final=tim.r.get(0x00, 0) & 1, cen_stopped_at_us=cen_stopped_at, uie=uie, irq_en=irq_en)


def intervals(edges):
    ts = [e[0] for e in edges[1:]]                        # фронты PA1 (без исходной точки)
    return [b - a for a, b in zip(ts, ts[1:])]


CASES = [
    ("base_250ms", "PR3_base_250ms", 250),
    ("v05_T1_90ms", "PR3_v05_T1_90ms", 90),
    ("v05_T2_45ms", "PR3_v05_T2_45ms", 45),
    ("diag_CEN0", "PR3_diag_CEN0", 45),
    ("diag_CEN0_STOP", "PR3_diag_CEN0_STOP", 45),
    ("diag_UIE0", "PR3_diag_UIE0", 45),
    ("diag_NVIC_OFF", "PR3_diag_NVIC_OFF", 45),
    ("diag_PSC3999", "PR3_diag_PSC3999", 45),
    ("diag_ARR_PLUS100", "PR3_diag_ARR_PLUS100", 45),
    ("diag_UIF_KEEP", "PR3_diag_UIF_KEEP", 45),
]


def main():
    os.makedirs(SIM, exist_ok=True)
    res, out, ok = [], [], True

    def expect(msg, cond):
        nonlocal ok
        out.append(f"  [{'OK' if cond else 'FAIL'}] {msg}")
        ok &= bool(cond)

    for name, elf, t_set in CASES:
        r = run_case(name, os.path.join(BUILD, elf + ".elf"))
        r["t_set_ms"] = t_set
        iv = intervals(r["edges"])
        r["intervals_ms"] = [x / 1000 for x in iv]
        res.append(r)
        c = r["cfg"]
        out.append(f"=== {name} (задано {t_set} мс) ===")
        out.append(f"  PSC = {c['psc']}, ARR = {c['arr']}, CR1 = 0x{c['cr1']:04X}, DIER = 0x{c['dier']:04X}, "
                   f"TIM2CLK = {c['f_tim2_hz'] / 1e6:.0f} МГц, NVIC ISER[28] = {c['iser_bit28']}, "
                   f"TIM2_IRQ приоритет = {c['ipr_tim2'] >> 4}, SR после инициализации = 0x{c['sr_after_init']:04X}")
        out.append(f"  расчётный интервал T = (PSC+1)(ARR+1)/f = {r['T_calc_us'] / 1000:.3f} мс; "
                   f"прерываний выполнено: {r['isr_calls']}, g_update_count = {r['g_update_count']}, "
                   f"фронтов PA1: {len(r['edges']) - 1}, UIF в конце = {r['uif_final']}")
        if iv:
            out.append("  интервалы между фронтами, мс: " + ", ".join(f"{x / 1000:.3f}" for x in iv[:6]))

    by = {r["name"]: r for r in res}
    out.append("=== проверки ===")
    for n, t in (("base_250ms", 250), ("v05_T1_90ms", 90), ("v05_T2_45ms", 45)):
        r = by[n]
        iv = r["intervals_ms"]
        expect(f"{n}: PSC = 7999, ARR = {t - 1}, CEN = 1, UIE = 1, NVIC разрешён, UIF очищен после UG",
               (r["cfg"]["psc"], r["cfg"]["arr"], r["cen"], r["uie"], r["irq_en"]) == (7999, t - 1, 1, 1, 1)
               and r["cfg"]["sr_after_init"] == 0)
        expect(f"{n}: 11 интервалов равны {t} мс (отклонение < 1 мкс), PA1 меняет состояние на каждом событии",
               len(iv) >= 10 and all(abs(x - t) < 1e-3 for x in iv) and r["isr_calls"] == 12
               and r["g_update_count"] == 12)
    d = by["diag_UIE0"]
    expect("diag_UIE0: прерываний нет, PA1 неподвижен, но флаг UIF установлен (событие обновления есть)",
           d["isr_calls"] == 0 and d["g_update_count"] == 0 and d["uif_final"] == 1 and len(d["edges"]) == 1)
    d = by["diag_NVIC_OFF"]
    expect("diag_NVIC_OFF: UIE = 1, но TIM2_IRQn запрещён — прерываний нет, UIF установлен",
           d["cfg"]["dier"] & 1 and d["isr_calls"] == 0 and d["uif_final"] == 1)
    d = by["diag_PSC3999"]
    expect("diag_PSC3999: интервал вдвое короче заданного (22,5 мс)",
           all(abs(x - 22.5) < 1e-3 for x in d["intervals_ms"]) and d["cfg"]["psc"] == 3999)
    d = by["diag_ARR_PLUS100"]
    expect("diag_ARR_PLUS100: интервал 145 мс вместо 45 мс", all(abs(x - 145) < 1e-3 for x in d["intervals_ms"]))
    d = by["diag_CEN0"]
    expect("diag_CEN0: счётчик не запущен (CEN = 0), фронтов нет, UIF не устанавливается",
           d["cen"] == 0 and len(d["edges"]) == 1 and d["isr_calls"] == 0 and d["uif_final"] == 0)
    d = by["diag_CEN0_STOP"]
    expect("diag_CEN0_STOP: 6 событий (5 интервалов по 45 мс), после 6-го CEN сброшен — счётчик остановлен, новых фронтов нет",
           d["cen"] == 1 and d["cen_final"] == 0 and d["isr_calls"] == 6 and d["g_update_count"] == 6
           and len(d["edges"]) == 7 and all(abs(x - 45) < 1e-3 for x in d["intervals_ms"]))
    d = by["diag_UIF_KEEP"]
    expect("diag_UIF_KEEP: UIF не очищен после UG — первое прерывание происходит сразу (t ≈ 0), а не через T",
           d["isr_calls"] >= 1 and d["edges"][1][0] < 10.0)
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
