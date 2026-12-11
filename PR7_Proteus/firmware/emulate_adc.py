"""
Проверка прошивок ПР7 без Proteus: ядро Cortex-M3 эмулируется Unicorn, периферия STM32F103C8 (RCC, GPIOA, ADC1,
USART1, часть NVIC) - программные модели.
  * ADC1: ADON, RSTCAL/CAL (сбрасываются аппаратно), запуск SWSTART при EXTSEL = 111 и EXTTRIG = 1, время
    преобразования (SMPR2 + 12,5) тактов ADC, DR = round(Uвх / VREF * 4095), EOC сбрасывается чтением DR,
    прерывание ADC1_2 (IRQ 18) через ISER и EOCIE.
  * Потенциометр 10 кОм между VREF и GND: положение движка x задаётся сценарием, Uвх = x * VREF (идеальный АЦП,
    шума нет; в дополнительном задании добавлен гауссов шум с заданным sigma, он назван моделью).
  * USART1: побитная передача по BRR/PCLK2; линия PA9 - список фронтов; Virtual Terminal декодирует линию на своей
    скорости (три выборки в середине бита, 16-кратная передискретизация), как в ПР4.
Запуск:  uv run --with unicorn --with pyelftools python emulate_adc.py
Результаты: ../sim/results.json, ../sim/run.log
"""
import bisect
import json
import math
import os
import random
import re
import sys
from fractions import Fraction

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_PRIMASK, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_XPSR,
                               UC_CPU_ARM_CORTEX_M3)

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
BUILD = os.path.join(HERE, "build")

FLASH, RAM = 0x08000000, 0x20000000
RCC_B, GPIOA_B, ADC1_B, USART1_B, NVIC_B = 0x40021000, 0x40010800, 0x40012400, 0x40013800, 0xE000E000
TRAMP = 0x0F000000          # адрес "возврата из прерывания": обработчик делает bx lr на эту ловушку
ADC_IRQ = 18                # ADC1_2_IRQn

APB2_IOPA, APB2_ADC1, APB2_USART1 = 1 << 2, 1 << 9, 1 << 14
SR_TXE, SR_TC = 1 << 7, 1 << 6
CR1_TE, CR1_UE = 1 << 3, 1 << 13
ADC_EOC, ADC_STRT = 1 << 1, 1 << 4
ADC_EOCIE = 1 << 5
ADON, CONT, CAL, RSTCAL, SWSTART, EXTTRIG = 1, 1 << 1, 1 << 2, 1 << 3, 1 << 22, 1 << 20
SMP_CYCLES = [1.5, 7.5, 13.5, 28.5, 41.5, 55.5, 71.5, 239.5]    # SMPR: число тактов выборки
T_STAB_US, CAL_CYCLES, RSTCAL_CYCLES = 1.0, 83, 10               # tSTAB, tCAL = 83 тактов ADC (справочные данные)

CHUNK = 32                  # инструкций между обращениями модели ко времени
CPI = 2.0                   # принятая оценка тактов на инструкцию (-O0, Cortex-M3)
VDDA_MV = 3300              # VREF: питание аналоговой части


# ---------------------------------------------------------------- сигнальные линии (как в ПР4)
class Line:
    """Логический сигнал как список фронтов (t, уровень); до первого фронта линия = 1 (покой)."""

    def __init__(self):
        self.t = [-1e18]
        self.v = [1]

    def set(self, t, v):
        if v == self.v[-1]:
            return
        assert t >= self.t[-1], "фронты должны идти по возрастанию времени"
        self.t.append(t)
        self.v.append(v)

    def at(self, t):
        return self.v[bisect.bisect_right(self.t, t) - 1]

    def edges(self):
        return [[round(a, 3), b] for a, b in zip(self.t[1:], self.v[1:])]


def put_frame(line, t0, byte, tb):
    """Кадр 8N1 на линию: старт 0, D0..D7 (младшим вперёд), стоп 1. tb - длительность бита, мкс."""
    bits = [0] + [(byte >> i) & 1 for i in range(8)] + [1]
    for i, b in enumerate(bits):
        line.set(t0 + i * tb, b)


def vote(line, t0, tb, i):
    """Три выборки в середине i-го бита (7/16, 8/16, 9/16): (значение по большинству, единодушны ли)."""
    s = [line.at(t0 + tb * (i + k / 16.0)) for k in (7, 8, 9)]
    return (1 if sum(s) >= 2 else 0), sum(s) in (0, 3)


def sample_frame(line, t0, tb):
    """Приём кадра по стартовому фронту t0. -> None (ложный старт) или dict(byte, fe, ne, bits, stop)."""
    st, uni0 = vote(line, t0, tb, 0)
    if st != 0:
        return None
    bits, ne = [], not uni0
    for i in range(1, 9):
        b, uni = vote(line, t0, tb, i)
        bits.append(b)
        ne |= not uni
    stop, unis = vote(line, t0, tb, 9)
    ne |= not unis
    byte = sum(b << i for i, b in enumerate(bits))
    return dict(byte=byte, fe=stop != 1, ne=ne, bits=bits, stop=stop)


def decode_uart(line, baud, t_from, t_to):
    """Расшифровка кадров с линии приёмником на скорости baud (модель Virtual Terminal)."""
    tb = 1e6 / baud
    out, cursor = [], t_from
    while True:
        i = bisect.bisect_left(line.t, cursor)
        while i < len(line.t) and not (line.v[i] == 0 and line.t[i] >= cursor):
            i += 1
        if i >= len(line.t) or line.t[i] >= t_to:
            return out
        t0 = line.t[i]
        fr = sample_frame(line, t0, tb)
        if fr is None:
            cursor = t0 + tb * 10 / 16
            continue
        fr["t0"] = t0
        out.append(fr)
        cursor = t0 + tb * (9 + 9 / 16)


# ---------------------------------------------------------------- модели периферии
class Rcc:
    def __init__(self):
        self.cr, self.cfgr, self.apb2enr = 0x83, 0, 0
        self.other = {}

    def pclk2(self):
        hpre = (self.cfgr >> 4) & 0xF
        ppre2 = (self.cfgr >> 11) & 0x7
        assert (self.cfgr >> 2) & 3 == 0, "в модели поддержан только HSI без PLL"
        div_h = 1 if hpre < 8 else 2 ** (hpre - 7) if hpre < 12 else 2 ** (hpre - 6)
        div_p = 1 if ppre2 < 4 else 2 ** (ppre2 - 3)
        return 8_000_000 // div_h // div_p

    def adc_clk(self):
        """ADCCLK = PCLK2 / (2, 4, 6, 8) по CFGR.ADCPRE[15:14]."""
        return self.pclk2() // (2 * (((self.cfgr >> 14) & 3) + 1))

    def read(self, uc, off, size, _):
        if off == 0x00:
            return self.cr | (0x2 if self.cr & 1 else 0)          # HSIRDY следует за HSION
        if off == 0x04:
            return (self.cfgr & ~0xC) | ((self.cfgr & 3) << 2)    # SWS = SW
        if off == 0x18:
            return self.apb2enr
        return self.other.get(off, 0)

    def write(self, uc, off, size, value, _):
        if off == 0x00:
            self.cr = value
        elif off == 0x04:
            self.cfgr = value
        elif off == 0x18:
            self.apb2enr = value
        else:
            self.other[off] = value


class Gpioa:
    def __init__(self, sim):
        self.sim = sim
        self.crl, self.crh, self.odr = 0x44444444, 0x44444444, 0

    def _on(self):
        return bool(self.sim.rcc.apb2enr & APB2_IOPA)

    def field(self, pin):
        """Поле MODE+CNF (4 бита) вывода PAn: 0x0 - аналоговый вход, 0x4 - плавающий вход (состояние после сброса)."""
        reg = self.crl if pin < 8 else self.crh
        return (reg >> (4 * (pin % 8))) & 0xF

    def pa9_af(self):
        """PA9 в режиме альтернативной функции (MODE9 != 00, CNF9 = 10/11): выводом управляет USART1."""
        return ((self.crh >> 4) & 3) != 0 and ((self.crh >> 6) & 3) >= 2

    def read(self, uc, off, size, _):
        if not self._on():
            return 0
        return {0x00: self.crl, 0x04: self.crh, 0x0C: self.odr}.get(off, 0)

    def write(self, uc, off, size, value, _):
        if not self._on():
            return
        if off == 0x00:
            self.crl = value
        elif off == 0x04:
            self.crh = value
        elif off == 0x0C:
            self.odr = value & 0xFFFF


class Adc1:
    """Регистры SR 0x00, CR1 0x04, CR2 0x08, SMPR1 0x0C, SMPR2 0x10, SQR1 0x2C, SQR2 0x30, SQR3 0x34, DR 0x4C."""

    def __init__(self, sim):
        self.sim = sim
        self.sr = self.cr1 = self.cr2 = self.smpr1 = self.smpr2 = 0
        self.sqr1 = self.sqr2 = self.sqr3 = self.dr = 0
        self.conv = None                    # (t_start, t_end, channel, uin_mv, code)
        self.cal_end = self.rst_end = self.adon_t = self.rst_end_t = self.cal_end_t = None
        self.log = []                       # завершённые преобразования
        self.cal_log = []                   # (t_ADON, t_RSTCAL, t_RSTCAL_end, t_CAL, t_CAL_end, tSTAB_ok)
        self._cal = [None] * 6
        self.swstart_ignored = 0
        self.eoc_irq_count = 0
        self.sigma_lsb = 0.0                # шум модели (только в доп. задании), коды АЦП
        self.rng = random.Random(7)

    def _on(self):
        return bool(self.sim.rcc.apb2enr & APB2_ADC1)

    def code_for(self, uin_mv):
        """Идеальный АЦП: D = round(Uвх / VREF * 4095) (точные дроби, .5 округляется вверх), 0 <= D <= 4095."""
        ideal = Fraction(uin_mv) * 4095 / VDDA_MV
        if self.sigma_lsb:
            ideal = ideal + Fraction(self.rng.gauss(0.0, self.sigma_lsb))
        return int(min(4095, max(0, math.floor(ideal + Fraction(1, 2)))))

    def update(self, now):
        if self.rst_end is not None and now >= self.rst_end:
            self.cr2 &= ~RSTCAL
            self.rst_end = None
            self._cal[2] = self.rst_end_t
        if self.cal_end is not None and now >= self.cal_end:
            self.cr2 &= ~CAL
            self.cal_end = None
            self._cal[4] = self.cal_end_t
            self.cal_log.append(tuple(self._cal))
        if self.conv and now >= self.conv[1]:
            self.sr = (self.sr | ADC_EOC) & ~ADC_STRT
            self.dr = self.conv[4]
            self.log.append(self.conv)
            self.conv = None

    def irq_line(self, now):
        self.update(now)
        return bool(self.cr1 & ADC_EOCIE and self.sr & ADC_EOC)

    def read(self, uc, off, size, _):
        if not self._on():
            return 0
        now = self.sim.now
        self.update(now)
        if off == 0x4C:
            self.sr &= ~ADC_EOC                              # чтение DR сбрасывает EOC
            return self.dr
        return {0x00: self.sr, 0x04: self.cr1, 0x08: self.cr2, 0x0C: self.smpr1, 0x10: self.smpr2,
                0x2C: self.sqr1, 0x30: self.sqr2, 0x34: self.sqr3}.get(off, 0)

    def write(self, uc, off, size, value, _):
        if not self._on():
            return
        now = self.sim.now
        self.update(now)
        if off == 0x00:
            self.sr &= value | ~0x1F                          # флаги сбрасываются записью 0
        elif off == 0x04:
            self.cr1 = value
        elif off == 0x08:
            old = self.cr2
            new = (value & ~(RSTCAL | CAL | SWSTART)) | (old & (RSTCAL | CAL))
            if value & ADON and not old & ADON:
                self.adon_t = now
                self._cal = [now, None, None, None, None, None]
            if not value & ADON:
                self.conv = None
            if value & RSTCAL and old & ADON and not old & RSTCAL:
                new |= RSTCAL
                self.rst_end_t = now + RSTCAL_CYCLES / self.sim.rcc.adc_clk() * 1e6
                self.rst_end = self.rst_end_t
                self._cal[1] = now
            if value & CAL and old & ADON and not old & CAL:
                new |= CAL
                self.cal_end_t = now + CAL_CYCLES / self.sim.rcc.adc_clk() * 1e6
                self.cal_end = self.cal_end_t
                self._cal[3] = now
                self._cal[5] = self.adon_t is not None and now - self.adon_t >= T_STAB_US
            self.cr2 = new
            if value & SWSTART:
                self._swstart(now)
        elif off == 0x0C:
            self.smpr1 = value
        elif off == 0x10:
            self.smpr2 = value
        elif off == 0x2C:
            self.sqr1 = value
        elif off == 0x30:
            self.sqr2 = value
        elif off == 0x34:
            self.sqr3 = value

    def _swstart(self, now):
        ext = (self.cr2 >> 17) & 7
        if not (self.cr2 & ADON and self.cr2 & EXTTRIG and ext == 7) or self.conv or self.cr2 & (CAL | RSTCAL):
            self.swstart_ignored += 1
            return
        ch = self.sqr3 & 0x1F
        smp = (self.smpr2 >> (3 * ch)) & 7 if ch < 10 else (self.smpr1 >> (3 * (ch - 10))) & 7
        t_conv = (SMP_CYCLES[smp] + 12.5) / self.sim.rcc.adc_clk() * 1e6
        uin = self.sim.pin_mv(ch, now)
        self.sr |= ADC_STRT
        self.conv = (now, now + t_conv, ch, uin, self.code_for(uin))


class Usart1:
    def __init__(self, sim):
        self.sim = sim
        self.cr1 = self.brr = 0
        self.busy_until = 0.0
        self.tdr_full, self.tdr_val = False, 0
        self.tx_frames = []                     # (t_start, t_end, byte, на_выводе)

    def tb(self):
        return self.brr / self.sim.rcc.pclk2() * 1e6 if self.brr else None

    def _on(self):
        return bool(self.sim.rcc.apb2enr & APB2_USART1)

    def _start_tx(self, t, byte):
        tb = self.tb()
        if tb is None or not (self.cr1 & CR1_UE and self.cr1 & CR1_TE):
            return
        on_pin = self.sim.gpioa.pa9_af()
        if on_pin:
            put_frame(self.sim.tx_line, t, byte, tb)
        self.busy_until = t + 10 * tb
        self.tx_frames.append([round(t, 3), round(self.busy_until, 3), byte, on_pin])

    def update(self, now):
        if self.tdr_full and self.busy_until <= now:
            self.tdr_full = False
            self._start_tx(self.busy_until, self.tdr_val)

    def sr(self, now):
        txe = not self.tdr_full
        return (SR_TXE if txe else 0) | (SR_TC if txe and now >= self.busy_until else 0)

    def read(self, uc, off, size, _):
        if not self._on():
            return 0
        now = self.sim.now
        self.update(now)
        if off == 0x00:
            return self.sr(now)
        return {0x08: self.brr, 0x0C: self.cr1}.get(off, 0)

    def write(self, uc, off, size, value, _):
        if not self._on():
            return
        now = self.sim.now
        self.update(now)
        if off == 0x04:
            if not (self.cr1 & CR1_UE and self.cr1 & CR1_TE) or self.tdr_full:
                return
            if self.busy_until <= now:
                self._start_tx(now, value & 0xFF)
            else:
                self.tdr_full, self.tdr_val = True, value & 0xFF
        elif off == 0x08:
            self.brr = value & 0xFFFF
        elif off == 0x0C:
            self.cr1 = value


class Nvic:
    """Минимальный NVIC: ISER/ICER; остальное - обычные регистры."""

    def __init__(self):
        self.iser = [0] * 8
        self.mem = {}

    def enabled(self, irq):
        return bool(self.iser[irq // 32] >> (irq % 32) & 1)

    def read(self, uc, off, size, _):
        if 0x100 <= off < 0x120:
            return self.iser[(off - 0x100) // 4]
        return self.mem.get((off, size), 0)

    def write(self, uc, off, size, value, _):
        if 0x100 <= off < 0x120:
            self.iser[(off - 0x100) // 4] |= value
        elif 0x180 <= off < 0x1A0:
            self.iser[(off - 0x180) // 4] &= ~value
        else:
            self.mem[(off, size)] = value


# ---------------------------------------------------------------- модель: МК + потенциометр + Virtual Terminal
class Sim:
    def __init__(self, elf_name, sigma_lsb=0.0):
        self.now = 0.0
        self.tx_line = Line()                            # PA9 (МК -> терминал)
        self.rcc, self.nvic = Rcc(), Nvic()
        self.gpioa, self.usart, self.adc = Gpioa(self), Usart1(self), Adc1(self)
        self.adc.sigma_lsb = sigma_lsb
        self.pot = [(-1.0, Fraction(0))]                 # (t, положение движка 0..1): Uвх = x * VREF
        self.isr_count = 0
        self.uc, self.syms = self._load(os.path.join(BUILD, elf_name + ".elf"))
        for base, dev, size in ((RCC_B, self.rcc, 0x400), (GPIOA_B, self.gpioa, 0x400), (ADC1_B, self.adc, 0x400),
                                (USART1_B, self.usart, 0x400), (NVIC_B, self.nvic, 0x1000)):
            self.uc.mmio_map(base, size, dev.read, None, dev.write, None)
        self.uc.mem_map(TRAMP, 0x1000)
        self.uc.mem_write(TRAMP, b"\xfe\xe7")             # b .  (Thumb)
        self.phases = []

    @staticmethod
    def _load(elf):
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

    # --- потенциометр
    def set_pot(self, x):
        """Движок потенциометра ставится в положение x (Fraction 0..1) в текущий момент."""
        self.pot.append((self.now, Fraction(x)))
        return self.now

    def pin_mv(self, ch, t):
        """Напряжение на входе канала ch в момент t, мВ (движок подключён к PA3 и PA4; остальные входы - 0)."""
        if ch not in (3, 4):
            return Fraction(0)
        i = bisect.bisect_right([p[0] for p in self.pot], t) - 1
        return self.pot[i][1] * VDDA_MV

    # --- переменные прошивки
    def var(self, name, size=1):
        return int.from_bytes(self.uc.mem_read(self.syms[name], size), "little")

    # --- ход времени
    def _irq(self, irq):
        uc = self.uc
        frame_regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12, UC_ARM_REG_LR)
        saved = [uc.reg_read(r) for r in frame_regs] + [uc.reg_read(UC_ARM_REG_PC) | 1, uc.reg_read(UC_ARM_REG_XPSR)]
        sp = uc.reg_read(UC_ARM_REG_SP) - 32
        uc.mem_write(sp, b"".join(v.to_bytes(4, "little") for v in saved))
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, TRAMP | 1)
        handler = int.from_bytes(uc.mem_read(FLASH + 4 * (16 + irq), 4), "little")
        n = [0]

        def count(_uc, _addr, _size, _ud):
            n[0] += 1

        h = uc.hook_add(UC_HOOK_CODE, count)
        self.now += 12 / 8.0                              # вход в прерывание: 12 тактов
        uc.emu_start(handler | 1, TRAMP, count=100000)
        uc.hook_del(h)
        self.now += n[0] * CPI / 8.0
        vals = [int.from_bytes(uc.mem_read(sp + 4 * i, 4), "little") for i in range(8)]
        for r, v in zip(frame_regs, vals):
            uc.reg_write(r, v)
        uc.reg_write(UC_ARM_REG_SP, sp + 32)
        uc.reg_write(UC_ARM_REG_PC, vals[6] & ~1)
        uc.reg_write(UC_ARM_REG_XPSR, vals[7])
        self.isr_count += 1

    def step(self):
        self.usart.update(self.now)                      # байт из TDR уходит в сдвиговый регистр
        if (self.nvic.enabled(ADC_IRQ) and self.uc.reg_read(UC_ARM_REG_PRIMASK) == 0
                and self.adc.irq_line(self.now)):
            self._irq(ADC_IRQ)
        self.uc.emu_start(self.uc.reg_read(UC_ARM_REG_PC) | 1, 0xFFFFFFFF, count=CHUNK)
        self.now += CHUNK * CPI / 8.0

    def run_until(self, t):
        while self.now < t:
            self.step()

    def run_lines(self, t_from, n, t_max=20e6):
        """Работать, пока не завершится n строк, начатых после t_from; затем до конца передачи."""
        t_lim = self.now + t_max
        while len([ln for ln in self.tx_lines() if ln[0] > t_from and ln[2]]) < n:
            self.run_until(self.now + 5e3)
            assert self.now < t_lim, "тайм-аут ожидания строк"
        while self.usart.tdr_full or self.now < self.usart.busy_until:
            self.step()

    def tx_lines(self):
        """Строки, переданные USART: (t_начала, t_конца, завершена ли '\\n')."""
        out, cur = [], None
        for t0, t1, b, _ in self.usart.tx_frames:
            if cur is None:
                cur = [t0, t1, False]
            cur[1] = t1
            if b == 0x0A:
                cur[2] = True
                out.append(tuple(cur))
                cur = None
        if cur is not None:
            out.append(tuple(cur))
        return out

    # --- терминал
    def phase(self, name, baud):
        self.phases.append(dict(name=name, baud=baud, t_from=self.now, t_to=None))

    def close_phase(self):
        self.phases[-1]["t_to"] = self.now

    def terminal_frames(self, ph):
        return decode_uart(self.tx_line, ph["baud"], ph["t_from"], ph["t_to"])


def show(b):
    return chr(b) if 32 <= b < 127 else {13: "\\r", 10: "\\n"}.get(b, f"\\x{b:02X}")


def split_lines(frames):
    """Кадры терминала -> список строк (по LF); строка = dict(text, raw, errs, t0)."""
    out, cur = [], []
    for fr in frames:
        cur.append(fr)
        if fr["byte"] == 0x0A and not fr["fe"]:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    res = []
    for ln in out:
        res.append(dict(t0=ln[0]["t0"], raw=[f["byte"] for f in ln], fe=sum(f["fe"] for f in ln),
                        ne=sum(f["ne"] for f in ln),
                        text="".join(chr(f["byte"]) for f in ln)))
    return res


LINE_RE = re.compile(r"^ADC=(\d+) U=(\d+) mV\r\n$")
LINE_AVG_RE = re.compile(r"^ADC=(\d+) AVG=(\d+) U=(\d+) mV\r\n$")


def lines_after(sim, t_set, ph_baud=9600, t_to=None):
    """Строки, которые терминал принял на скорости ph_baud после момента t_set (начатые после него)."""
    fr = decode_uart(sim.tx_line, ph_baud, t_set, t_to if t_to is not None else sim.now)
    return split_lines(fr)


def level_run(sim, levels, n_lines=2):
    """Для каждого положения движка: поставить, дождаться n строк, взять принятое терминалом (9600)."""
    out = []
    for pct in levels:
        t_set = sim.set_pot(Fraction(pct, 100))
        sim.run_lines(t_set, n_lines)
        lines = [ln for ln in lines_after(sim, t_set) if ln["text"].startswith("ADC")][:n_lines]
        out.append(dict(pct=pct, t_set=t_set, lines=lines))
    return out


def formula_mv(code, vref=3300):
    """Формула листинга 9.20: mv = (code * VREF_MV + 2047) / 4095 (целочисленно)."""
    return (code * vref + 2047) // 4095


def parse(line):
    mt = LINE_RE.match(line["text"])
    return (int(mt.group(1)), int(mt.group(2))) if mt else None


def regs(sim):
    a, g, r = sim.adc, sim.gpioa, sim.rcc
    return dict(apb2enr=r.apb2enr, cfgr=r.cfgr, adc_clk=r.adc_clk(), pclk2=r.pclk2(), crl=g.crl, crh=g.crh,
                sqr1=a.sqr1, sqr3=a.sqr3, smpr1=a.smpr1, smpr2=a.smpr2, cr1=a.cr1, cr2=a.cr2,
                brr=sim.usart.brr, usart_cr1=sim.usart.cr1, tb_us=sim.usart.tb(),
                iser0=sim.nvic.iser[0], swstart_ignored=a.swstart_ignored, isr_count=sim.isr_count,
                conv_us=[round(c[1] - c[0], 4) for c in a.log[:3]], n_conv=len(a.log),
                cal=[[round(x, 3) if isinstance(x, float) else x for x in c] for c in a.cal_log])


# ---------------------------------------------------------------- сценарии
def scenario_common_poll():
    sim = Sim("PR7_ch3_poll")
    res = level_run(sim, (0, 25, 50, 75, 100))
    return sim, res


def scenario_common_irq():
    sim = Sim("PR7_ch3_irq")
    res = level_run(sim, (50,))
    return sim, res


def scenario_variant():
    """Канал 4, опрос: три точки варианта, затем диагностика (терминал 4800) и восстановление (9600)."""
    sim = Sim("PR7_ch4_poll")
    res = level_run(sim, (10, 50, 90))
    # диагностика: движок в точке 2 (50 %), терминал переключён на 4800 - МК не менялся (BRR = 0x0341)
    t_set = sim.set_pot(Fraction(50, 100))
    sim.phase("ok", 9600)
    sim.run_lines(t_set, 2)
    sim.close_phase()
    sim.phase("diag4800", 4800)
    t0 = sim.now
    sim.run_lines(t0, 3)
    sim.close_phase()
    sim.phase("recovered", 9600)
    t0 = sim.now
    sim.run_lines(t0, 2)
    sim.close_phase()
    return sim, res


def scenario_avg(sigma, n_lines=50):
    sim = Sim("PR7_ch4_avg16", sigma_lsb=sigma)
    t_set = sim.set_pot(Fraction(1, 2))
    sim.run_lines(t_set, n_lines, t_max=120e6)
    return sim, t_set


def main():
    os.makedirs(SIM, exist_ok=True)
    out, ok = [], True

    def expect(name, cond, detail=""):
        nonlocal ok
        out.append(f"[{'OK' if cond else 'FAIL'}] {name}" + (f"   ({detail})" if detail else ""))
        ok &= bool(cond)

    results = {}

    # ---------------- общая часть, опрос
    print("общая часть: опрос ...", flush=True)
    sim, lv = scenario_common_poll()
    r = regs(sim)
    results["common_poll"] = dict(regs=r, levels=[dict(pct=x["pct"], lines=x["lines"]) for x in lv])
    out.append("=== a) общая часть: ADC3, опрос, терминал 9600 ===")
    out.append(f"APB2ENR = 0x{r['apb2enr']:04X}, CFGR = 0x{r['cfgr']:08X}, ADCCLK = {r['adc_clk']} Гц, "
               f"GPIOA->CRL = 0x{r['crl']:08X}, CRH = 0x{r['crh']:08X}")
    out.append(f"SQR1 = 0x{r['sqr1']:08X}, SQR3 = 0x{r['sqr3']:08X}, SMPR2 = 0x{r['smpr2']:08X}, CR2 = 0x{r['cr2']:08X}, "
               f"BRR = 0x{r['brr']:04X}, USART CR1 = 0x{r['usart_cr1']:04X}")
    out.append(f"время преобразования (SWSTART -> EOC), мкс: {r['conv_us']}; калибровка (t мкс: ADON, RSTCAL, конец RSTCAL, "
               f"CAL, конец CAL, tSTAB выдержано): {r['cal']}")
    expect("RCC->APB2ENR: включены IOPAEN, ADC1EN, USART1EN",
           r["apb2enr"] & (APB2_IOPA | APB2_ADC1 | APB2_USART1) == APB2_IOPA | APB2_ADC1 | APB2_USART1,
           f"0x{r['apb2enr']:04X}")
    expect("RCC->CFGR: ADCPRE = 00, ADCCLK = PCLK2/2 = 4 МГц", (r["cfgr"] >> 14) & 3 == 0 and r["adc_clk"] == 4_000_000)
    expect("GPIOA->CRL: поле PA3 = 0x0 (аналоговый вход, MODE = 00, CNF = 00)", (r["crl"] >> 12) & 0xF == 0,
           f"CRL=0x{r['crl']:08X}")
    expect("ADC1->SQR3 = 3, SQR1 = 0 (одно преобразование канала 3)", r["sqr3"] == 3 and r["sqr1"] == 0)
    expect("ADC1->SMPR2: поле канала 3 = 5 (55,5 такта), остальные поля 0", (r["smpr2"] >> 9) & 7 == 5
           and r["smpr2"] & ~(7 << 9) == 0, f"SMPR2=0x{r['smpr2']:08X}")
    expect("ADC1->CR2: ADON = 1, EXTSEL = 111, EXTTRIG = 1; RSTCAL и CAL сброшены аппаратно",
           r["cr2"] & ADON and (r["cr2"] >> 17) & 7 == 7 and r["cr2"] & EXTTRIG and not r["cr2"] & (RSTCAL | CAL),
           f"CR2=0x{r['cr2']:08X}")
    cal = r["cal"][0]
    expect("калибровка: RSTCAL и CAL сбрасываются аппаратно (в модели RSTCAL - 10 тактов, принято; CAL - 83 такта = 20,75 мкс), запуск не раньше tSTAB = 1 мкс после ADON",
           abs((cal[4] - cal[3]) - 20.75) < 0.01 and cal[5] is True, f"CAL {cal[3]:.2f} -> {cal[4]:.2f} мкс")
    expect("время преобразования (55,5 + 12,5) / 4 МГц = 17,00 мкс", all(abs(x - 17.0) < 1e-6 for x in r["conv_us"]),
           str(r["conv_us"]))
    expect("USART1: BRR = 0x0341 = 833, PCLK2 = 8 МГц - бит 104,125 мкс (9603,8 бод, +0,04 %), CR1: TE и UE",
           r["brr"] == 0x0341 and r["pclk2"] == 8_000_000 and abs(r["tb_us"] - 104.125) < 1e-9
           and r["usart_cr1"] & (CR1_TE | CR1_UE) == CR1_TE | CR1_UE)
    expect("GPIOA->CRH: PA9 = 0xA (альтернативная функция push-pull, 2 МГц)", (r["crh"] >> 4) & 0xF == 0xA)
    codes_exp = {0: 0, 25: 1024, 50: 2048, 75: 3071, 100: 4095}
    poll_codes = {}
    for x in lv:
        pct = x["pct"]
        got = [parse(ln) for ln in x["lines"]]
        poll_codes[pct] = got
        out.append(f"  {pct:>3} %: " + " | ".join(repr(ln["text"]) for ln in x["lines"]))
        u_set = Fraction(pct, 100) * VDDA_MV
        d_calc = float(u_set * 4095 / VDDA_MV)
        expect(f"опрос {pct} % VREF: две строки подряд, код {codes_exp[pct]} (Dрасч = {d_calc:.2f}, таблица 9.38)",
               all(g is not None for g in got) and len(got) == 2 and all(g[0] == codes_exp[pct] for g in got),
               str(got))
        expect(f"опрос {pct} %: U в строке = (D·3300 + 2047) / 4095 по формуле листинга",
               all(g is not None and g[1] == formula_mv(g[0]) for g in got))
    nframes = decode_uart(sim.tx_line, 9600, 0, sim.now)
    expect("терминал 9600: все кадры принятых строк без ошибок кадра и шума (FE = 0, NE = 0)",
           len(nframes) > 40 and not any(f["fe"] or f["ne"] for f in nframes), f"кадров {len(nframes)}")
    expect("в режиме опроса прерывание ADC не использовалось (ISER0 бит 18 = 0, обработчик не вызывался)",
           not r["iser0"] >> ADC_IRQ & 1 and r["isr_count"] == 0 and not r["cr1"] & ADC_EOCIE)
    expect("SWSTART ни разу не проигнорирован моделью (EXTSEL/EXTTRIG настроены верно)", r["swstart_ignored"] == 0)

    # ---------------- общая часть, прерывание
    print("общая часть: прерывание ...", flush=True)
    sim2, lv2 = scenario_common_irq()
    r2 = regs(sim2)
    results["common_irq"] = dict(regs=r2, levels=[dict(pct=x["pct"], lines=x["lines"]) for x in lv2])
    out.append("")
    out.append("=== b) общая часть: ADC3, прерывание, 50 % ===")
    out.append(f"CR1 = 0x{r2['cr1']:08X}, ISER0 = 0x{r2['iser0']:08X}, вызовов обработчика {r2['isr_count']}, "
               f"преобразований {r2['n_conv']}; строки: " + " | ".join(repr(ln["text"]) for ln in lv2[0]["lines"]))
    got2 = [parse(ln) for ln in lv2[0]["lines"]]
    expect("прерывание: ADC1->CR1.EOCIE = 1, NVIC ISER0 бит 18 (ADC1_2) = 1",
           bool(r2["cr1"] & ADC_EOCIE) and bool(r2["iser0"] >> ADC_IRQ & 1))
    expect("прерывание: число вызовов ADC1_2_IRQHandler равно числу преобразований",
           r2["isr_count"] == r2["n_conv"] and r2["isr_count"] >= 2, f"{r2['isr_count']} / {r2['n_conv']}")
    expect("прерывание 50 %: код 2048, совпадает с режимом опроса",
           all(g is not None for g in got2) and all(g[0] == 2048 for g in got2) and got2[0][0] == poll_codes[50][0][0],
           str(got2))
    expect("прерывание: формула мВ в строке верна и терминал 9600 принял строки без ошибок кадра",
           all(g[1] == formula_mv(g[0]) for g in got2)
           and not any(f["fe"] or f["ne"] for f in decode_uart(sim2.tx_line, 9600, 0, sim2.now)))

    # ---------------- вариант 5, диагностика
    print("вариант 5 и диагностика ...", flush=True)
    sim3, lv3 = scenario_variant()
    r3 = regs(sim3)
    var_codes = {10: 410, 50: 2048, 90: 3686}
    results["variant"] = dict(regs=r3, levels=[dict(pct=x["pct"], lines=x["lines"]) for x in lv3])
    out.append("")
    out.append("=== c) вариант 5: ADC4 (PA4), опрос, уровни 10; 50; 90 % ===")
    out.append(f"GPIOA->CRL = 0x{r3['crl']:08X}, SQR3 = {r3['sqr3']}, SMPR2 = 0x{r3['smpr2']:08X}, "
               f"CR2 = 0x{r3['cr2']:08X}, BRR = 0x{r3['brr']:04X}")
    expect("вариант: GPIOA->CRL поле PA4 = 0x0 (аналоговый вход)", (r3["crl"] >> 16) & 0xF == 0, f"CRL=0x{r3['crl']:08X}")
    expect("вариант: ADC1->SQR3 = 4, SQR1 = 0", r3["sqr3"] == 4 and r3["sqr1"] == 0)
    expect("вариант: SMPR2 поле канала 4 (биты 14:12) = 5 (55,5 такта), остальные поля 0",
           (r3["smpr2"] >> 12) & 7 == 5 and r3["smpr2"] & ~(7 << 12) == 0, f"SMPR2=0x{r3['smpr2']:08X}")
    expect("вариант: ADC1->CR2: ADON, EXTSEL = 111, EXTTRIG; ADCCLK = 4 МГц",
           r3["cr2"] & ADON and (r3["cr2"] >> 17) & 7 == 7 and r3["cr2"] & EXTTRIG and r3["adc_clk"] == 4_000_000)
    var_parsed = {}
    for x in lv3:
        pct = x["pct"]
        got = [parse(ln) for ln in x["lines"]]
        var_parsed[pct] = got
        d_calc = float(Fraction(pct, 100) * 4095)
        out.append(f"  {pct:>3} %: " + " | ".join(repr(ln["text"]) for ln in x["lines"]))
        expect(f"вариант {pct} % VREF: код {var_codes[pct]} (Dрасч = {d_calc:.1f}), U в строке по формуле листинга",
               all(g is not None for g in got) and all(g[0] == var_codes[pct] and g[1] == formula_mv(g[0]) for g in got),
               str(got))
    expect("вариант: все три точки (410, 2048, 3686) отличаются от Dрасч не более чем на 0,5 кода (|ΔD| ≤ 1)",
           all(abs(var_codes[p] - float(Fraction(p, 100) * 4095)) <= 1 for p in var_codes))

    ph = {p["name"]: p for p in sim3.phases}
    ok_lines = split_lines(sim3.terminal_frames(ph["ok"]))
    ok_parsed = [parse(ln) for ln in ok_lines if ln["raw"][-1] == 10]
    ph_d = ph["diag4800"]
    d_frames = sim3.terminal_frames(ph_d)
    d_lines = split_lines(d_frames)
    d_text = "".join(chr(f["byte"]) if 32 <= f["byte"] < 127 else "." for f in d_frames)
    n_fe = sum(f["fe"] for f in d_frames)
    n_ne = sum(f["ne"] for f in d_frames)
    same9600 = split_lines(decode_uart(sim3.tx_line, 9600, ph_d["t_from"], ph_d["t_to"]))
    rec_lines = split_lines(sim3.terminal_frames(ph["recovered"]))
    rec_parsed = [parse(ln) for ln in rec_lines if ln["raw"][-1] == 10]
    out.append("")
    out.append("=== d) диагностика: терминал 4800 при передаче МК 9600 ===")
    out.append("исправное состояние (терминал 9600): " + " | ".join(repr(ln["text"]) for ln in ok_lines))
    out.append(f"терминал 4800: принято кадров {len(d_frames)}, FE = {n_fe}, NE = {n_ne}; байты: "
               + " ".join(f"{f['byte']:02X}" for f in d_frames[:24]) + " ...")
    out.append("терминал 4800, символы: " + d_text[:60])
    out.append("те же сигналы, терминал 9600: " + " | ".join(repr(ln["text"]) for ln in same9600))
    out.append("восстановление (терминал 9600): " + " | ".join(repr(ln["text"]) for ln in rec_lines))
    out.append(f"BRR при диагностике = 0x{r3['brr']:04X} (изменений в МК нет)")
    expect("диагностика, до изменения (терминал 9600, 50 %): строки 'ADC=2048 U=1650 mV'",
           len(ok_parsed) == 2 and all(g == (2048, 1650) for g in ok_parsed), str(ok_parsed))
    expect("диагностика: терминал 4800 принял кадров, но ни одной строки 'ADC=... mV' (0 корректных строк)",
           len(d_frames) > 20 and sum(1 for ln in d_lines if parse(ln)) == 0 and "ADC=" not in d_text)
    expect("диагностика: у терминала 4800 есть ошибки кадра (FE) и шума (NE) - стоп-бит читается как 0",
           n_fe > 0 and n_ne > 0, f"FE={n_fe}, NE={n_ne} из {len(d_frames)}")
    expect("диагностика: принятый поток не совпадает с переданным (байты искажены)",
           [f["byte"] for f in d_frames[:8]] != list(b"ADC=2048"))
    expect("диагностика: те же фронты на PA9, прочитанные на 9600, дают верные строки (МК исправен, причина - скорость терминала)",
           len(same9600) >= 2 and all(parse(ln) == (2048, 1650) for ln in same9600[:-1] if ln["raw"][-1] == 10))
    expect("диагностика: BRR не менялся (0x0341), изменялась только скорость терминала (4800)", r3["brr"] == 0x0341)
    expect("восстановление (терминал 9600, точка 50 %): строка 'ADC=2048 U=1650 mV', ошибок кадра нет",
           len(rec_parsed) == 2 and all(g == (2048, 1650) for g in rec_parsed)
           and not any(f["fe"] or f["ne"] for f in sim3.terminal_frames(ph["recovered"])))
    results["diag"] = dict(
        ok=[ln["text"] for ln in ok_lines], d_bytes=[f["byte"] for f in d_frames],
        d_fe=[bool(f["fe"]) for f in d_frames], d_ne=[bool(f["ne"]) for f in d_frames],
        d_text=d_text, n_fe=n_fe, n_ne=n_ne, n_frames=len(d_frames),
        same9600=[ln["text"] for ln in same9600], rec=[ln["text"] for ln in rec_lines],
        phases={k: dict(t_from=v["t_from"], t_to=v["t_to"], baud=v["baud"]) for k, v in ph.items()},
        tx_edges=sim3.tx_line.edges(), tx_frames=sim3.usart.tx_frames)

    # ---------------- дополнительное: среднее по 16
    SIGMA = 1.5
    print("дополнительное задание: шум и среднее по 16 ...", flush=True)
    sim4, t_set = scenario_avg(SIGMA)
    fr4 = decode_uart(sim4.tx_line, 9600, t_set, sim4.now)
    ln4 = [ln for ln in split_lines(fr4) if ln["raw"][-1] == 10]
    rows = []
    for ln in ln4:
        mt = LINE_AVG_RE.match(ln["text"])
        if mt:
            rows.append(tuple(int(g) for g in mt.groups()))
    raw_all = [r_[0] for r_ in rows]
    raw30, avg30, mv30 = raw_all[16:46], [r_[1] for r_ in rows[16:46]], [r_[2] for r_ in rows[16:46]]
    rng_raw, rng_avg = max(raw30) - min(raw30), max(avg30) - min(avg30)
    avg_exact = [sum(raw_all[i - 15:i + 1]) / 16 for i in range(16, 46)]   # то же среднее без округления до целого
    mean = lambda v: sum(v) / len(v)                                    # noqa: E731
    std = lambda v: (sum((x - mean(v)) ** 2 for x in v) / (len(v) - 1)) ** 0.5   # noqa: E731
    out.append("")
    out.append(f"=== e) дополнительное: ADC4, 50 %, модель шума sigma = {SIGMA} LSB, среднее по 16 ===")
    out.append(f"строк разобрано {len(rows)}; 30 одиночных кодов: {raw30}")
    out.append(f"30 усреднённых: {avg30}")
    out.append("30 усреднённых без округления до целого: " + ", ".join(f"{x:.3f}" for x in avg_exact))
    out.append(f"диапазон одиночных {rng_raw} ({min(raw30)}..{max(raw30)}), усреднённых {rng_avg} ({min(avg30)}..{max(avg30)}); "
               f"среднее {mean(raw30):.2f} / {mean(avg30):.2f}; СКО {std(raw30):.2f} / {std(avg30):.2f}; "
               f"без округления: диапазон {max(avg_exact) - min(avg_exact):.3f}, СКО {std(avg_exact):.3f}")
    expect("доп. задание: получено не менее 46 строк формата 'ADC=.. AVG=.. U=.. mV' (16 на заполнение окна + 30)",
           len(rows) >= 46, f"{len(rows)}")
    expect("доп. задание: среднее окна совпадает с пересчётом по 16 последним кодам (контроль прошивки)",
           all(rows[i][1] == (sum(raw_all[i - 15:i + 1]) + 8) // 16 for i in range(15, len(rows))))
    expect("доп. задание: формула мВ применена к усреднённому коду",
           all(r_[2] == formula_mv(r_[1]) for r_ in rows))
    expect("доп. задание: диапазон усреднённых значений меньше диапазона одиночных", rng_avg < rng_raw,
           f"{rng_avg} < {rng_raw}")
    expect("доп. задание: СКО усреднённых заметно меньше СКО одиночных (ожидается около sigma/4)",
           std(avg30) < std(raw30) / 2, f"{std(avg30):.2f} < {std(raw30):.2f}/2")
    expect("доп. задание: среднее значение ряда не смещено шумом (в пределах 1 LSB от 2047,5 / 2048)",
           abs(mean(avg30) - 2047.5) < 1.0, f"{mean(avg30):.2f}")
    results["avg"] = dict(sigma=SIGMA, raw=raw_all, avg=[r_[1] for r_ in rows], mv=[r_[2] for r_ in rows],
                          raw30=raw30, avg30=avg30, mv30=mv30, rng_raw=rng_raw, rng_avg=rng_avg,
                          std_raw=std(raw30), std_avg=std(avg30), avg_exact=avg_exact, rng_exact=max(avg_exact) - min(avg_exact),
                          std_exact=std(avg_exact), mean_raw=mean(raw30), mean_avg=mean(avg30))

    out.append("ИТОГ: " + ("все проверки пройдены" if ok else "ЕСТЬ ОШИБКИ"))
    text = "\n".join(out)
    print(text)
    with open(os.path.join(SIM, "run.log"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    with open(os.path.join(SIM, "results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
