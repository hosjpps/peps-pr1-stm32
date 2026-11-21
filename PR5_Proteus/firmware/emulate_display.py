"""
Проверка прошивок ПР5 (STM32F103C8) без Proteus. Ядро Cortex-M3 эмулируется Unicorn; RCC, GPIOA, TIM2 и NVIC -
программные модели. Время считается в тактах ядра (1 команда = 1 такт, 8 МГц, как в ЛР2); по записям в
GPIOA (CRL, BSRR) строится журнал уровней PA0..PA7 с метками времени (аналог Logic Analyzer).

Статика: программа выполняется с нуля до бесконечного цикла, журнал содержит запись CRL и запись BSRR.
Последовательный вывод: после инициализации (останов перед первой проверкой display_event в основном цикле)
моделируется ход времени: событие обновления TIM2 наступает каждые (PSC+1)(ARR+1)/f_TIM2 секунд (значения
из регистров модели); при разрешённых UIE и TIM2_IRQn реальный машинный код TIM2_IRQHandler выполняется на
эмуляторе, затем основной цикл выполняется до возврата в начало (там обработчик уже поставил флаг,
и цикл выводит следующую цифру). Диагностика: тот же журнал, индикатор подключён с поменянными линиями a и g.

Запуск:  uv run --with unicorn --with pyelftools python emulate_display.py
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

import indicator as ind

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
BUILD = os.path.join(HERE, "build")
OBJDUMP = os.path.expanduser("~/tools/armgcc/pkg/Payload/bin/arm-none-eabi-objdump")

FLASH, RAM = 0x08000000, 0x20000000
RCC_B, GPIOA_B, TIM2_B, NVIC_B = 0x40021000, 0x40010800, 0x40000000, 0xE000E000
TRAMP = FLASH + 0xFF00           # адрес «возврата из прерывания» (EXC_RETURN в модели)
TIM2_IRQ = 28
ISR_ENTRY = ISR_EXIT = 12        # такты входа и выхода из прерывания Cortex-M3
F_CPU = 8_000_000
SEQ = [3, 1, 4, 1]
T_SYM_MS = 450


class Ctx:
    cyc = 0                      # текущее время в тактах


class Regs:
    def __init__(self, init=None):
        self.r = dict(init or {})

    def read(self, uc, off, size, _):
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        self.r[off] = value


class Gpio:
    """GPIOA: CRL 0x00, ODR 0x0C, BSRR 0x10. Журнал: (такт, 'CRL'|'BSRR', значение, ODR после записи)."""

    def __init__(self, ctx, rcc):
        self.ctx, self.rcc = ctx, rcc
        self.r = {0x00: 0x44444444, 0x04: 0x44444444, 0x0C: 0}
        self.log = []
        self.clk_on_first_write = None

    def read(self, uc, off, size, _):
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        if self.clk_on_first_write is None:
            self.clk_on_first_write = bool(self.rcc.r.get(0x18, 0) & 4)       # RCC_APB2ENR.IOPAEN
        if off == 0x10:
            self.r[0x0C] = (self.r[0x0C] | (value & 0xFFFF)) & ~(value >> 16) & 0xFFFF
            self.log.append((self.ctx.cyc, "BSRR", value, self.r[0x0C]))
        else:
            self.r[off] = value
            if off == 0x00:
                self.log.append((self.ctx.cyc, "CRL", value, self.r[0x0C]))


class Tim2:
    """CR1 0x00, DIER 0x0C, SR 0x10, EGR 0x14, CNT 0x24, PSC 0x28, ARR 0x2C."""

    def __init__(self, ctx):
        self.ctx, self.r, self.cen_cyc = ctx, {}, None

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
            if off == 0x00 and value & 1 and self.cen_cyc is None:
                self.cen_cyc = self.ctx.cyc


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


def poll_loop_address(elf):
    """Адрес первой команды основного цикла main_seq.c: следующая за вызовом Timer_Init."""
    out = subprocess.run([OBJDUMP, "-d", elf], capture_output=True, text=True).stdout
    lines = out.splitlines()
    for i, ln in enumerate(lines):
        if re.search(r"\bbl\s+[0-9a-f]+ <Timer_Init>", ln):
            return int(re.match(r"\s*([0-9a-f]+):", lines[i + 1]).group(1), 16)
    raise RuntimeError("вызов Timer_Init не найден")


def make_machine(elf):
    ctx = Ctx()
    uc, syms = load(elf)
    rcc = Regs({0x00: 0x83})
    gpioa, tim, nvic = None, Tim2(ctx), Nvic()
    gpioa = Gpio(ctx, rcc)
    for base, dev in ((RCC_B, rcc), (GPIOA_B, gpioa), (TIM2_B, tim), (NVIC_B, nvic)):
        uc.mmio_map(base, 0x1000, dev.read, None, dev.write, None)

    def tick(u, a, s, d):
        ctx.cyc += 1
    uc.hook_add(UC_HOOK_CODE, tick)
    return ctx, uc, syms, rcc, gpioa, tim, nvic


def codes_from_log(log):
    """Моменты изменения кода на PA0..PA7: [(t_us, код)]; пока CRL не настроен, линии не управляются."""
    out, cur, driven = [], None, False
    for cyc, kind, val, odr in log:
        if kind == "CRL":
            driven = all(((val >> (4 * i)) & 3) != 0 for i in range(8))
        if driven and (cur is None or (odr & 0xFF) != cur):
            cur = odr & 0xFF
            out.append((cyc / F_CPU * 1e6, cur))
    return out


def run_static(digit):
    elf = os.path.join(BUILD, f"PR5_static_d{digit}.elf")
    ctx, uc, syms, rcc, gpioa, tim, nvic = make_machine(elf)
    uc.emu_start(uc.reg_read(UC_ARM_REG_PC) | 1, 0xFFFFFFFF, count=20000)
    return dict(name=f"static_d{digit}", digit=digit, log=gpioa.log, crl=gpioa.r[0x00], odr=gpioa.r[0x0C] & 0xFF,
                n_bsrr=sum(1 for e in gpioa.log if e[1] == "BSRR"), clk_ok=gpioa.clk_on_first_write,
                changes=codes_from_log(gpioa.log), t_end_us=ctx.cyc / F_CPU * 1e6)


def run_seq(events=12):
    elf = os.path.join(BUILD, "PR5_seq.elf")
    ctx, uc, syms, rcc, gpioa, tim, nvic = make_machine(elf)
    loop = poll_loop_address(elf)
    visits = {"n": 0, "stop_at": 1}

    def at_loop(u, a, s, d):
        visits["n"] += 1
        if visits["n"] >= visits["stop_at"]:
            u.emu_stop()
    uc.hook_add(UC_HOOK_CODE, at_loop, None, loop, loop)
    uc.emu_start(uc.reg_read(UC_ARM_REG_PC) | 1, 0xFFFFFFFF, count=2_000_000)
    assert uc.reg_read(UC_ARM_REG_PC) == loop, "программа не дошла до основного цикла"

    handler = syms["TIM2_IRQHandler"] | 1
    psc, arr = tim.r.get(0x28, 0), tim.r.get(0x2C, 0)
    ppre1 = (rcc.r.get(0x04, 0) >> 8) & 7
    f_tim = F_CPU * (1 if ppre1 < 4 else 2)
    cfg = dict(psc=psc, arr=arr, cr1=tim.r.get(0x00, 0), dier=tim.r.get(0x0C, 0), sr_after_init=tim.r.get(0x10, 0),
               iser_bit28=(nvic.iser >> TIM2_IRQ) & 1, ipr_tim2=nvic.ipr.get(0x400 + TIM2_IRQ, 0), f_tim2_hz=f_tim,
               crl=gpioa.r[0x00], odr_after_init=gpioa.r[0x0C] & 0xFF)
    t_cycles = round((psc + 1) * (arr + 1) / f_tim * F_CPU)
    t_calc_ms = (psc + 1) * (arr + 1) / f_tim * 1e3
    cen = tim.r.get(0x00, 0) & 1
    uie = tim.r.get(0x0C, 0) & 1
    irq_en = (nvic.iser >> TIM2_IRQ) & 1
    isr_calls, events_t = 0, []
    pc = loop | 1
    for k in range(1, events + 1):
        if not (cen and uie and irq_en):
            break
        ctx.cyc = tim.cen_cyc + k * t_cycles          # момент события обновления
        tim.r[0x10] = tim.r.get(0x10, 0) | 1
        saved = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(13)] + [uc.reg_read(UC_ARM_REG_SP), uc.reg_read(UC_ARM_REG_LR)]
        uc.reg_write(UC_ARM_REG_LR, TRAMP | 1)
        ctx.cyc += ISR_ENTRY
        uc.emu_start(handler, TRAMP, count=2000)
        ctx.cyc += ISR_EXIT
        isr_calls += 1
        events_t.append(ctx.cyc / F_CPU * 1e6)
        for i in range(13):
            uc.reg_write(UC_ARM_REG_R0 + i, saved[i])
        uc.reg_write(UC_ARM_REG_SP, saved[13])
        uc.reg_write(UC_ARM_REG_LR, saved[14])
        visits.update(n=0, stop_at=2)                  # первый проход - обработка флага, второй - возврат в начало цикла
        uc.emu_start(pc, 0xFFFFFFFF, count=2000)
        assert uc.reg_read(UC_ARM_REG_PC) == loop
    return dict(name="seq", cfg=cfg, t_calc_ms=t_calc_ms, log=gpioa.log, isr_calls=isr_calls, event_us=events_t,
                changes=codes_from_log(gpioa.log), clk_ok=gpioa.clk_on_first_write, cen=cen, uie=uie, irq_en=irq_en,
                n_bsrr=sum(1 for e in gpioa.log if e[1] == "BSRR"), t_cen_us=tim.cen_cyc / F_CPU * 1e6)


def main():
    os.makedirs(SIM, exist_ok=True)
    out, ok = [], True

    def expect(msg, cond):
        nonlocal ok
        out.append(f"  [{'OK' if cond else 'FAIL'}] {msg}")
        ok &= bool(cond)

    # ---------------------------------------------------------------- статика
    static = {}
    out.append("=== Статический вывод (листинг 9.13), STM32F103C8 ===")
    for d in range(10):
        r = run_static(d)
        static[d] = r
        out.append(f"  цифра {d}: CRL = 0x{r['crl']:08X}, PA7..PA0 = 0x{r['odr']:02X} (ожидается 0x{ind.CODES[d]:02X}), "
                   f"записей BSRR: {r['n_bsrr']}, код установлен через {r['changes'][-1][0]:.1f} мкс после сброса")
    expect("CRL = 0x22222222 для всех 10 прошивок", all(r["crl"] == 0x22222222 for r in static.values()))
    expect("тактирование GPIOA (IOPAEN) включено до первой записи в порт", all(r["clk_ok"] for r in static.values()))
    for d, r in static.items():
        expect(f"цифра {d}: код порта 0x{r['odr']:02X} = таблица 9.21 (0x{ind.CODES[d]:02X}), сегменты {ind.name(ind.lit(r['odr']))}",
               r["odr"] == ind.CODES[d] and ind.recognized(ind.lit(r["odr"])) == d)
    expect("после инициализации и до вывода цифры все линии в нуле (BSRR = 0x00FF0000), код выводится одной записью BSRR",
           all(r["log"][1][2] == 0x00FF0000 and r["n_bsrr"] == 2 for r in static.values()))

    # ---------------------------------------------------------------- последовательный вывод
    seq = run_seq()
    c = seq["cfg"]
    out.append("=== Последовательный вывод 3-1-4-1, T_симв = 450 мс ===")
    out.append(f"  PSC = {c['psc']}, ARR = {c['arr']}, CR1 = 0x{c['cr1']:04X}, DIER = 0x{c['dier']:04X}, "
               f"TIM2CLK = {c['f_tim2_hz'] / 1e6:.0f} МГц, NVIC ISER[28] = {c['iser_bit28']}, SR после инициализации = "
               f"0x{c['sr_after_init']:04X}, CRL = 0x{c['crl']:08X}, PA7..PA0 после инициализации = 0x{c['odr_after_init']:02X}")
    out.append(f"  расчётный интервал T = (PSC+1)(ARR+1)/f = {seq['t_calc_ms']:.3f} мс; прерываний выполнено {seq['isr_calls']}, "
               f"записей BSRR {seq['n_bsrr']}")
    ch = seq["changes"]
    codes = [x[1] for x in ch]
    times_ms = [x[0] / 1000 for x in ch]
    seq["code_times_ms"] = times_ms
    out.append("  изменения кода: " + ", ".join(f"0x{cd:02X} @ {t:.4f} мс" for t, cd in zip(times_ms, codes)))
    first = times_ms[1:]                       # изменение 0 - исходный нулевой код после инициализации
    iv = [b - a for a, b in zip(first, first[1:])]
    seq["intervals_ms"] = iv
    mean = sum(iv) / len(iv)
    seq["mean_ms"], seq["delta_pct"] = mean, abs(mean - T_SYM_MS) / T_SYM_MS * 100
    out.append(f"  интервалов между сменами кода: {len(iv)}, T_изм(среднее) = {mean:.4f} мс, δT = {seq['delta_pct']:.5f} %")
    expect("PSC = 7999, ARR = 449, CEN = 1, UIE = 1, NVIC разрешён, UIF очищен после UG",
           (c["psc"], c["arr"], seq["cen"], seq["uie"], seq["irq_en"], c["sr_after_init"]) == (7999, 449, 1, 1, 1, 0))
    expect("CRL = 0x22222222, тактирование GPIOA включено до записи в порт", c["crl"] == 0x22222222 and seq["clk_ok"])
    expect("расчётный интервал (PSC+1)(ARR+1)/TIM2CLK = 450 мс", abs(seq["t_calc_ms"] - 450) < 1e-9)
    expect("до первого события индикатор погашен (код 0x00), первая цифра выводится по событию таймера",
           codes[0] == 0x00 and abs(times_ms[1] - 450) < 0.1)
    want = [ind.CODES[SEQ[i % 4]] for i in range(len(codes) - 1)]
    expect(f"последовательность кодов 0x4F, 0x06, 0x66, 0x06 повторяется ({len(codes) - 1} смен, не менее 8)",
           len(codes) - 1 >= 8 and codes[1:] == want)
    expect(f"измерено {len(iv)} интервалов (не менее 5), каждый равен 450 мс с точностью 1 мкс",
           len(iv) >= 5 and all(abs(x - T_SYM_MS) < 1e-3 for x in iv))
    expect("прерываний столько же, сколько смен кода (одно событие - одна смена), BSRR: 2 записи инициализации + по одной на смену",
           seq["isr_calls"] == len(codes) - 1 == seq["n_bsrr"] - 1)

    # ---------------------------------------------------------------- диагностика a <-> g
    out.append("=== Диагностика: линии a и g поменяны местами (PA0 -> g, PA6 -> a) ===")
    diag = []
    for d in SEQ:
        cd = ind.CODES[d]
        good, bad = ind.lit(cd), ind.lit(cd, ind.SWAP_AG)
        rec = ind.recognized(bad)
        diag.append(dict(digit=d, code=cd, good=sorted(good), bad=sorted(bad), shown=rec))
        out.append(f"  цифра {d}, код 0x{cd:02X}: исправная схема {ind.name(good)}; при a<->g {ind.name(bad)} -> "
                   + (f"читается как {rec}" if rec is not None else "не цифра"))
    expect("прошивка и код порта при диагностике те же: PA7..PA0 = 0x4F, 0x06, 0x66, 0x06 (Logic Analyzer подключён к выводам МК)",
           codes[1:5] == [0x4F, 0x06, 0x66, 0x06])
    expect("цифры 3 и 1 при a<->g выглядят правильно (3 использует оба сегмента a и g, 1 - ни одного)",
           [x["shown"] for x in diag] == [3, 1, None, 1])
    expect("цифра 4 искажается: вместо b, c, f, g включены a, b, c, f - не цифра",
           ind.name(frozenset(diag[2]["bad"])) == "abcf" and diag[2]["shown"] is None)
    extra = {}
    for d in range(10):
        bad = ind.lit(ind.CODES[d], ind.SWAP_AG)
        extra[d] = dict(bad=sorted(bad), shown=ind.recognized(bad))
    changed = [d for d in range(10) if extra[d]["bad"] != sorted(ind.lit(ind.CODES[d]))]
    expect(f"из десяти цифр изменяются только те, где a и g включены не вместе: {changed}", changed == [0, 4, 7])
    expect("все изменённые цифры (0, 4, 7) не читаются как цифры", all(extra[d]["shown"] is None for d in changed))
    restored = [ind.recognized(ind.lit(ind.CODES[d], ind.NORMAL)) for d in SEQ]
    expect("после восстановления проводов (a-PA0, g-PA6) на индикаторе читаются 3, 1, 4, 1", restored == SEQ)
    out.append("ИТОГ: " + ("все проверки пройдены" if ok else "ЕСТЬ ОШИБКИ"))

    text = "\n".join(out)
    print(text)
    with open(os.path.join(SIM, "run.log"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    res = dict(static={str(d): r for d, r in static.items()}, seq=seq, diag=diag, diag_all=extra)
    with open(os.path.join(SIM, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
