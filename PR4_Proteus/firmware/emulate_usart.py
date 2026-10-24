"""
Проверка прошивок ПР4 без Proteus: ядро Cortex-M3 эмулируется Unicorn, периферия STM32F103C8 (RCC, GPIOA,
USART1, часть NVIC) - программные модели. Линии PA9 (TX) и PA10 (RX) описаны как временные диаграммы
(списки фронтов), поэтому передатчик, приёмник USART и модель Virtual Terminal работают именно со временем:
длительность бита передатчика = BRR / PCLK2, приёмник ищет стартовый фронт и выбирает биты по трём выборкам
в середине бита (16-кратная передискретизация, большинство голосов), Virtual Terminal делает то же на своей скорости.

Запуск:  uv run --with unicorn --with pyelftools python emulate_usart.py
Результаты: ../sim/results.json, ../sim/run.log
"""
import bisect
import json
import os
import sys

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_XPSR,
                               UC_CPU_ARM_CORTEX_M3)

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
BUILD = os.path.join(HERE, "build")

FLASH, RAM = 0x08000000, 0x20000000
RCC_B, GPIOA_B, USART1_B, NVIC_B = 0x40021000, 0x40010800, 0x40013800, 0xE000E000
TRAMP = 0x0F000000          # адрес "возврата из прерывания": обработчик делает bx lr на эту ловушку
USART1_IRQ = 37

SR_TXE, SR_TC, SR_RXNE, SR_ORE, SR_NE, SR_FE = 1 << 7, 1 << 6, 1 << 5, 1 << 3, 1 << 2, 1 << 1
CR1_RE, CR1_TE, CR1_UE, CR1_RXNEIE = 1 << 2, 1 << 3, 1 << 13, 1 << 5
APB2_IOPA, APB2_USART1 = 1 << 2, 1 << 14

CHUNK = 32                  # инструкций между обращениями модели ко времени
CPI = 2.0                   # принятая оценка тактов на инструкцию (-O0, Cortex-M3)


# ---------------------------------------------------------------- сигнальные линии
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
    """Приём кадра по стартовому фронту t0. -> None (ложный старт) или dict(byte, fe, ne, bits, samples)."""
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
        self.led = []                                       # (t, уровень PA1)

    def _on(self):
        return bool(self.sim.rcc.apb2enr & APB2_IOPA)       # без тактирования порта регистры не доступны

    def read(self, uc, off, size, _):
        if not self._on():
            return 0
        if off == 0x00:
            return self.crl
        if off == 0x04:
            return self.crh
        if off == 0x08:
            return self.sim.term_tx.at(self.sim.now) << 10  # IDR: PA10 = линия от терминала
        if off == 0x0C:
            return self.odr
        return 0

    def pa9_af(self):
        """PA9 в режиме альтернативной функции (MODE9 != 00, CNF9 = 10/11): выводом управляет USART1."""
        return ((self.crh >> 4) & 3) != 0 and ((self.crh >> 6) & 3) >= 2

    def _pin9(self):
        """Уровень на выводе PA9 (линия к RXD терминала): AF - сигнал TXD USART, выход GPIO - бит ODR9,
        вход - линия не управляется (принято: покой, высокий уровень)."""
        mode, cnf = (self.crh >> 4) & 3, (self.crh >> 6) & 3
        if mode == 0:
            lvl = 1
        elif cnf >= 2:
            lvl = self.sim.txd_line.at(self.sim.now)
        else:
            lvl = (self.odr >> 9) & 1
        self.sim.tx_line.set(self.sim.now, lvl)

    def _set_odr(self, v):
        old, old9 = (self.odr >> 1) & 1, (self.odr >> 9) & 1
        self.odr = v & 0xFFFF
        if ((self.odr >> 1) & 1) != old or not self.led:
            self.led.append([round(self.sim.now, 3), (self.odr >> 1) & 1])
        if ((self.odr >> 9) & 1) != old9:
            self._pin9()

    def write(self, uc, off, size, value, _):
        if not self._on():
            return
        if off == 0x00:
            self.crl = value
        elif off == 0x04:
            old9 = (self.crh >> 4) & 0xF
            self.crh = value
            if (value >> 4) & 0xF != old9:
                self._pin9()
        elif off == 0x0C:
            self._set_odr(value)
        elif off == 0x10:
            self._set_odr((self.odr | (value & 0xFFFF)) & ~(value >> 16))
        elif off == 0x14:
            self._set_odr(self.odr & ~value)


class Usart1:
    def __init__(self, sim):
        self.sim = sim
        self.cr1 = self.cr2 = self.cr3 = self.brr = 0
        self.rxne = self.ore = self.fe = self.ne = False
        self.dr_rx = 0
        self.seq_sr = False                     # SR был прочитан -> чтение DR сбросит флаги ошибок
        self.busy_until = 0.0                   # конец кадра в сдвиговом регистре передатчика
        self.tdr_full, self.tdr_val = False, 0
        self.tx_lost = 0
        self.tx_frames = []                     # (t_start, t_end, byte)
        self.rx_frames = []
        self.rx_cursor = 0.0
        self.brr_div = 1                        # внесение неисправности: BRR уменьшен в N раз

    # --- служебное
    def tb(self):
        return self.brr / self.sim.rcc.pclk2() * 1e6 if self.brr else None

    def _on(self):
        return bool(self.sim.rcc.apb2enr & APB2_USART1)

    def _start_tx(self, t, byte):
        tb = self.tb()
        if tb is None or not (self.cr1 & CR1_UE and self.cr1 & CR1_TE):
            return
        put_frame(self.sim.txd_line, t, byte, tb)
        on_pin = self.sim.gpioa.pa9_af()                # без AF сигнал TXD на вывод PA9 не попадает
        if on_pin:
            put_frame(self.sim.tx_line, t, byte, tb)
        self.busy_until = t + 10 * tb
        self.tx_frames.append([round(t, 3), round(self.busy_until, 3), byte, on_pin])

    def update(self, now):
        # передатчик: байт из TDR уходит в сдвиговый регистр, когда он освободился
        if self.tdr_full and self.busy_until <= now:
            self.tdr_full = False
            self._start_tx(self.busy_until, self.tdr_val)
        # приёмник
        if not (self.cr1 & CR1_UE and self.cr1 & CR1_RE) or not self.brr:
            self.rx_cursor = max(self.rx_cursor, now)
            return
        line, tb = self.sim.term_tx, self.tb()
        while True:
            i = bisect.bisect_right(line.t, self.rx_cursor)
            while i < len(line.t) and line.v[i] != 0:
                i += 1
            if i >= len(line.t) or line.t[i] > now:
                return
            t0 = line.t[i]
            t_done = t0 + tb * (9 + 9 / 16)
            if t_done > now:
                return
            fr = sample_frame(line, t0, tb)
            if fr is None:
                self.rx_cursor = t0 + tb * 10 / 16
                self.rx_frames.append(dict(t0=round(t0, 3), t_done=None, false_start=True))
                continue
            lost = self.rxne
            if lost:
                self.ore = True                 # DR не прочитан: новый байт теряется
            else:
                self.dr_rx, self.rxne = fr["byte"], True
                self.fe |= fr["fe"]
                self.ne |= fr["ne"]
            self.rx_frames.append(dict(t0=round(t0, 3), t_done=round(t_done, 3), byte=fr["byte"], fe=fr["fe"],
                                       ne=fr["ne"], lost=lost, bits=fr["bits"], stop=fr["stop"]))
            self.rx_cursor = t_done

    def sr(self, now):
        txe = not self.tdr_full
        tc = txe and now >= self.busy_until
        return ((SR_TXE if txe else 0) | (SR_TC if tc else 0) | (SR_RXNE if self.rxne else 0)
                | (SR_ORE if self.ore else 0) | (SR_NE if self.ne else 0) | (SR_FE if self.fe else 0))

    def irq_line(self, now):
        self.update(now)
        return bool(self.cr1 & CR1_RXNEIE and (self.rxne or self.ore))

    # --- регистры
    def read(self, uc, off, size, _):
        if not self._on():
            return 0
        now = self.sim.now
        self.update(now)
        if off == 0x00:
            self.seq_sr = True
            return self.sr(now)
        if off == 0x04:
            v = self.dr_rx
            self.rxne = False
            if self.seq_sr:
                self.ore = self.ne = self.fe = False
            self.seq_sr = False
            return v
        return {0x08: self.brr, 0x0C: self.cr1, 0x10: self.cr2, 0x14: self.cr3}.get(off, 0)

    def write(self, uc, off, size, value, _):
        if not self._on():
            return
        now = self.sim.now
        self.update(now)
        if off == 0x04:                         # DR
            self.seq_sr = False
            if not (self.cr1 & CR1_UE and self.cr1 & CR1_TE):
                return
            if self.tdr_full:
                self.tx_lost += 1
            elif self.busy_until <= now:
                self._start_tx(now, value & 0xFF)
            else:
                self.tdr_full, self.tdr_val = True, value & 0xFF
        elif off == 0x08:
            self.brr = (value & 0xFFFF) // self.brr_div
        elif off == 0x0C:
            if (self.cr1 & CR1_RE and self.cr1 & CR1_UE) and not (value & CR1_RE and value & CR1_UE):
                self.rx_cursor = now            # приём выключен: кадр в процессе приёма пропадает
            if not (self.cr1 & CR1_RE and self.cr1 & CR1_UE) and (value & CR1_RE and value & CR1_UE):
                self.rx_cursor = now
            self.cr1 = value
        elif off == 0x10:
            self.cr2 = value
        elif off == 0x14:
            self.cr3 = value
        elif off == 0x00:                       # запись в SR: RXNE и TC сбрасываются записью 0
            if not value & SR_RXNE:
                self.rxne = False


class Nvic:
    """Минимальный NVIC: ISER/ICER/ISPR/ICPR, приоритеты; остальное - обычные регистры."""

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


# ---------------------------------------------------------------- модель: МК + Virtual Terminal
class Sim:
    def __init__(self, elf_name, brr_div=1):
        self.now = 0.0
        self.tx_line, self.term_tx = Line(), Line()      # PA9 (МК -> терминал), PA10 (терминал -> МК)
        self.txd_line = Line()                           # сигнал TXD внутри USART1 (до мультиплексора вывода PA9)
        self.rcc, self.nvic = Rcc(), Nvic()
        self.gpioa, self.usart = Gpioa(self), Usart1(self)
        self.usart.brr_div = brr_div
        self.in_isr, self.isr_count, self.max_fill = False, 0, 0
        self.uc, self.syms = self._load(os.path.join(BUILD, elf_name + ".elf"))
        for base, dev, size in ((RCC_B, self.rcc, 0x400), (GPIOA_B, self.gpioa, 0x400),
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

    # --- переменные прошивки
    def var(self, name, size=1):
        return int.from_bytes(self.uc.mem_read(self.syms[name], size), "little")

    # --- ход времени
    def _irq(self):
        uc = self.uc
        frame_regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12, UC_ARM_REG_LR)
        saved = [uc.reg_read(r) for r in frame_regs] + [uc.reg_read(UC_ARM_REG_PC) | 1, uc.reg_read(UC_ARM_REG_XPSR)]
        sp = uc.reg_read(UC_ARM_REG_SP) - 32
        uc.mem_write(sp, b"".join(v.to_bytes(4, "little") for v in saved))
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, TRAMP | 1)
        handler = int.from_bytes(uc.mem_read(FLASH + 4 * (16 + USART1_IRQ), 4), "little")
        self.in_isr = True
        n = [0]

        def count(_uc, _addr, _size, _ud):
            n[0] += 1

        h = uc.hook_add(UC_HOOK_CODE, count)
        self.now += 12 / 8.0                              # вход в прерывание: 12 тактов
        uc.emu_start(handler | 1, TRAMP, count=100000)
        uc.hook_del(h)
        self.now += n[0] * CPI / 8.0
        self.in_isr = False
        vals = [int.from_bytes(uc.mem_read(sp + 4 * i, 4), "little") for i in range(8)]
        for r, v in zip(frame_regs, vals):
            uc.reg_write(r, v)
        uc.reg_write(UC_ARM_REG_SP, sp + 32)
        uc.reg_write(UC_ARM_REG_PC, vals[6] & ~1)
        uc.reg_write(UC_ARM_REG_XPSR, vals[7])
        self.isr_count += 1
        if "rx_head" in self.syms:
            self.max_fill = max(self.max_fill, (self.var("rx_head") - self.var("rx_tail")) & 15)

    def step(self):
        if self.nvic.enabled(USART1_IRQ) and self.usart.irq_line(self.now):
            self._irq()
        self.uc.emu_start(self.uc.reg_read(UC_ARM_REG_PC) | 1, 0xFFFFFFFF, count=CHUNK)
        self.now += CHUNK * CPI / 8.0

    def run_until(self, t):
        while self.now < t:
            self.step()

    def run_while(self, cond, t_max):
        while cond() and self.now < t_max:
            self.step()
        assert self.now < t_max, "тайм-аут ожидания в эмуляции"

    def wait_tx_idle(self, t_max=2e6):
        """Ждать, пока МК закончит передачу (TDR пуст, сдвиговый регистр свободен)."""
        t_lim = self.now + t_max
        self.run_while(lambda: self.usart.tdr_full or self.now < self.usart.busy_until, t_lim)

    def settle(self, us):
        self.run_until(self.now + us)

    # --- терминал
    def type(self, data, baud, gap_bits=0.0, start_delay_us=0.0):
        """Virtual Terminal передаёт байты по линии PA10 на скорости baud. -> (t начала, t конца)."""
        tt = 1e6 / baud
        t = max(self.now, self.term_tx.t[-1]) + start_delay_us
        first = t
        for b in data:
            put_frame(self.term_tx, t, b, tt)
            t += (10 + gap_bits) * tt
        return first, t

    def phase(self, name, term_baud):
        self.phases.append(dict(name=name, baud=term_baud, t_from=self.now, t_to=None))

    def close_phase(self):
        self.phases[-1]["t_to"] = self.now

    def terminal_view(self, ph):
        """Что принял Virtual Terminal на линии PA9 за фазу ph (на скорости терминала)."""
        return decode_uart(self.tx_line, ph["baud"], ph["t_from"], ph["t_to"])


def show(b):
    return chr(b) if 32 <= b < 127 else {13: "\\r", 10: "\\n"}.get(b, f"\\x{b:02X}")


def text_of(frames):
    return "".join(show(f["byte"]) if not f["fe"] else "?" for f in frames)


# ---------------------------------------------------------------- сценарии
STARTUP_BASE = b"PR4-01 STM32 READY\r\n"     # базовая часть: листинг 9.5 методических указаний без изменений
STARTUP = b"PR4-05 STM32 READY\r\n"          # индивидуальная часть: вариант 5
BAUD_V = 38400
CMD_V = b"E"


def boot(sim, baud):
    sim.phase("start", baud)
    sim.run_while(lambda: len(sim.usart.tx_frames) < len(STARTUP), 5e6)
    sim.wait_tx_idle()
    sim.close_phase()


def finish(name, sim, **extra):
    u = sim.usart
    return dict(
        name=name, brr=u.brr, cr1=u.cr1, rcc_apb2enr=sim.rcc.apb2enr, gpioa_crl=sim.gpioa.crl,
        gpioa_crh=sim.gpioa.crh, gpioa_odr=sim.gpioa.odr, pclk2=sim.rcc.pclk2(), tb_us=u.tb(),
        t_end_us=round(sim.now, 1),
        led=sim.gpioa.led, tx_edges=sim.tx_line.edges(), rx_edges=sim.term_tx.edges(),
        txd_edges=sim.txd_line.edges(),
        tx_frames=u.tx_frames, rx_frames=u.rx_frames, tx_lost=u.tx_lost, isr_count=sim.isr_count,
        phases=[dict(p, frames=[dict(t0=round(f["t0"], 3), byte=f["byte"], fe=f["fe"], ne=f["ne"])
                                for f in sim.terminal_view(p)]) for p in sim.phases],
        **extra)


def scenario_normal(name, elf, baud, brr_expect, cmd):
    """Терминал и МК на одной скорости. Запуск, ввод 'Hello', команды cmd, cmd (c1, c2)."""
    sim = Sim(elf)
    boot(sim, baud)
    frame = 10e6 / baud
    for key, data in (("hello", b"Hello"), ("c1", cmd), ("c2", cmd)):
        sim.phase(key, baud)
        _, t_end = sim.type(data, baud, gap_bits=10)
        sim.run_until(t_end + 3 * frame)
        sim.wait_tx_idle()
        sim.close_phase()
    return finish(name, sim, baud=baud, brr_expect=brr_expect)


def scenario_brr_half(name, elf, baud, cmd):
    """Дополнительно: BRR уменьшен вдвое (скорость МК вдвое выше), терминал остаётся на baud."""
    sim = Sim(elf, brr_div=2)
    sim.phase("start", baud)
    sim.run_while(lambda: len(sim.usart.tx_frames) < len(STARTUP), 5e6)
    sim.wait_tx_idle()
    sim.close_phase()
    for key, data in (("cmd", cmd), ("Hello", b"Hello")):
        sim.phase(key, baud)
        _, t_end = sim.type(data, baud, gap_bits=10)
        sim.run_until(t_end + 3 * (10e6 / baud) / 2)
        sim.wait_tx_idle()
        sim.close_phase()
    return finish(name, sim, baud=baud)


def scenario_irq(name, elf, baud, data, stall=False):
    sim = Sim(elf)
    boot(sim, baud)
    sim.phase("burst", baud)
    _, t_end = sim.type(data, baud, gap_bits=0)       # символы идут подряд, без пауз между кадрами
    t_lim = t_end + (len(data) + 10) * 10e6 / baud + (400e3 if stall else 0)
    sim.run_until(t_end + 2 * 10e6 / baud)
    sim.run_until(t_lim)
    sim.wait_tx_idle()
    sim.close_phase()
    res = finish(name, sim, baud=baud, sent=data.decode(), overflow=sim.var("rx_overflow"),
                 head=sim.var("rx_head"), tail=sim.var("rx_tail"), err_flags=sim.var("rx_error_flags", 4),
                 max_fill=sim.max_fill, stall=stall)
    return res


# ---------------------------------------------------------------- измерения по журналу линии
def measure_frame(res, byte):
    """Измерение кадра эхо-символа byte (первого после строки запуска) по фронтам линии PA9."""
    fr = [f for f in res["tx_frames"][len(STARTUP):] if f[2] == byte][0]
    t0, t1 = fr[0], fr[1]
    ed = [e for e in res["tx_edges"] if t0 - 1e-3 <= e[0] < t1 - 1e-3]
    iv = [(ed[i][0], ed[i + 1][0] - ed[i][0], ed[i][1]) for i in range(len(ed) - 1)]
    return dict(t_start=t0, t_end=t1, edges=ed, intervals=[dict(t=a, dt=b, level=c) for a, b, c in iv])


def main():
    os.makedirs(SIM, exist_ok=True)
    out, ok = [], True

    def expect(name, cond, detail=""):
        nonlocal ok
        out.append(f"[{'OK' if cond else 'FAIL'}] {name}" + (f"   ({detail})" if detail else ""))
        ok &= bool(cond)

    results = {}
    scen = [
        ("base", lambda: scenario_normal("base", "PR4_STM32_BASE", 9600, 833, b"A")),
        ("v05", lambda: scenario_normal("v05", "PR4_STM32_V05", BAUD_V, 208, CMD_V)),
        ("diag_gpio", lambda: scenario_normal("diag_gpio", "PR4_STM32_V05_DIAG", BAUD_V, 208, CMD_V)),
        ("diag_brr", lambda: scenario_brr_half("diag_brr", "PR4_STM32_V05", BAUD_V, CMD_V)),
        ("irq", lambda: scenario_irq("irq", "PR4_STM32_IRQ", BAUD_V, b"ABCDEFGH")),
        ("irq_15", lambda: scenario_irq("irq_15", "PR4_STM32_IRQ_STALL", BAUD_V, b"ABCDEFGHIJKLMNO", True)),
        ("irq_20", lambda: scenario_irq("irq_20", "PR4_STM32_IRQ_STALL", BAUD_V, b"ABCDEFGHIJKLMNOPQRST", True)),
    ]
    for key, fn in scen:
        results[key] = fn()
        print("сценарий", key, "готов", flush=True)

    def view(res, phase):
        p = next(p for p in res["phases"] if p["name"] == phase)
        return text_of(p["frames"])

    S1 = "PR4-01 STM32 READY\\r\\n"
    S5 = "PR4-05 STM32 READY\\r\\n"

    # ---- a) BASE 9600
    r = results["base"]
    out.append("=== a) BASE: 9600 8N1, терминал 9600 ===")
    out.append(f"BRR = {r['brr']} (0x{r['brr']:04X}), PCLK2 = {r['pclk2']} Гц, CRL = 0x{r['gpioa_crl']:08X}, "
               f"CRH = 0x{r['gpioa_crh']:08X}, APB2ENR = 0x{r['rcc_apb2enr']:04X}, CR1 = 0x{r['cr1']:04X}")
    out.append("терминал принял при запуске: " + view(r, "start"))
    out.append("эхо 'Hello': " + view(r, "hello") + "; эхо 'A': " + view(r, "c1") + " / " + view(r, "c2"))
    out.append("светодиод PA1 (t мкс, уровень): " + str(r["led"]))
    expect("BASE: BRR = 833 = 0x0341", r["brr"] == 833 == 0x341)
    expect("BASE: PCLK2 = 8 МГц", r["pclk2"] == 8_000_000)
    expect("BASE: регистры GPIO: CRL.PA1 = 0x2 (выход 2 МГц push-pull), CRH.PA9 = 0xA (AF push-pull), "
           "PA10 = 0x4 (вход без подтяжки)",
           (r["gpioa_crl"] >> 4) & 0xF == 2 and (r["gpioa_crh"] >> 4) & 0xF == 0xA
           and (r["gpioa_crh"] >> 8) & 0xF == 4, f"CRL=0x{r['gpioa_crl']:08X} CRH=0x{r['gpioa_crh']:08X}")
    expect("BASE: терминал принял ровно '" + S1 + "'", view(r, "start") == S1)
    expect("BASE: эхо 'Hello' и 'A' принято терминалом без искажений",
           view(r, "hello") == "Hello" and view(r, "c1") == "A" and view(r, "c2") == "A")
    expect("BASE: светодиод: 0 после инициализации, 1 после первой 'A', 0 после второй",
           [v for _, v in r["led"]] == [0, 1, 0], str(r["led"]))
    expect("BASE: ошибок приёма нет (нет FE/NE/ORE у принятых кадров)",
           all(not f.get("fe") and not f.get("ne") and not f.get("lost") for f in r["rx_frames"]))

    # ---- b) V05 38400
    r = results["v05"]
    m = measure_frame(r, 0x45)
    iv = m["intervals"]
    t_start = m["edges"][0][0]
    t_stop_rise = m["edges"][-1][0]
    tb_nom = 1e6 / BAUD_V
    n_bits = [round(x["dt"] / tb_nom) for x in iv]
    tb_meas = (t_stop_rise - t_start) / 9
    frame_meas = m["t_end"] - m["t_start"]
    starts = [f[0] for f in r["tx_frames"][:len(STARTUP)]]
    period = (starts[-1] - starts[0]) / (len(starts) - 1)
    per_iv = [x["dt"] / n for x, n in zip(iv, n_bits)]
    bits = [0] + [(0x45 >> i) & 1 for i in range(8)] + [1]
    dec_bits = []
    for i in range(10):
        tt = t_start + (i + 0.5) * tb_meas
        v = 1
        for e in m["edges"]:
            if e[0] <= tt:
                v = e[1]
        dec_bits.append(v)
    out.append("")
    out.append("=== b) V05: 38400 8N1, опрос, команда 'E' ===")
    out.append(f"BRR = {r['brr']} (0x{r['brr']:04X}), расчётная скорость 8e6/BRR = {8e6 / r['brr']:.2f} бит/с, "
               f"бит = {r['tb_us']:.3f} мкс")
    out.append("терминал принял при запуске: " + view(r, "start"))
    out.append("эхо 'Hello': " + view(r, "hello") + "; 'E': " + view(r, "c1") + " / " + view(r, "c2"))
    out.append("светодиод PA1: " + str(r["led"]))
    out.append("эхо-кадр 'E' на PA9 (t мкс, уровень): " + str(m["edges"]))
    out.append("интервалы между фронтами (мкс, битов): " + ", ".join(f"{x['dt']:.2f} ({n}Т)" for x, n in zip(iv, n_bits)))
    out.append("Tбит по интервалам: " + ", ".join(f"{x:.3f}" for x in per_iv) + f"; среднее {sum(per_iv) / len(per_iv):.3f} мкс")
    out.append(f"Tбит по 9 битам старт..стоп = {tb_meas:.3f} мкс; кадр {frame_meas:.3f} мкс; "
               f"период кадров при непрерывной передаче {period:.3f} мкс")
    f_act = 1e6 / tb_meas
    out.append(f"фактическая скорость {f_act:.2f} бит/с, отклонение скорости {100 * (f_act - BAUD_V) / BAUD_V:+.4f} %, "
               f"отклонение длительности бита {100 * (tb_meas - tb_nom) / tb_nom:+.4f} %")
    out.append("декодирование по фронтам в середине бит: " + "".join(map(str, dec_bits)))
    expect("V05: BRR = 208 = 0x00D0 (мантисса 13, дробь 0)",
           r["brr"] == 208 == 0x00D0 and r["brr"] >> 4 == 13 and r["brr"] & 15 == 0)
    expect("V05: PCLK2 = 8 МГц", r["pclk2"] == 8_000_000)
    expect("V05: CRH.PA9 = 0xA (AF push-pull), PA10 = 0x4, CRL.PA1 = 0x2",
           (r["gpioa_crh"] >> 4) & 0xF == 0xA and (r["gpioa_crh"] >> 8) & 0xF == 4 and (r["gpioa_crl"] >> 4) & 0xF == 2)
    expect("V05: терминал (38400) принял '" + S5 + "'", view(r, "start") == S5)
    expect("V05: эхо 'Hello', 'E', 'E' без искажений",
           view(r, "hello") == "Hello" and view(r, "c1") == "E" and view(r, "c2") == "E")
    expect("V05: светодиод 0 -> 1 -> 0 (только от 'E', не от 'Hello')", [v for _, v in r["led"]] == [0, 1, 0], str(r["led"]))
    expect("V05: ошибок приёма нет (FE/NE/ORE)",
           all(not f.get("fe") and not f.get("ne") and not f.get("lost") for f in r["rx_frames"]))
    expect("V05: кадр 'E': 7 интервалов между 8 фронтами (не менее пяти)", len(iv) == 7 and len(m["edges"]) == 8)
    expect("V05: интервалы кратны биту: 1, 1, 1, 1, 3, 1, 1 бит", n_bits == [1, 1, 1, 1, 3, 1, 1], str(n_bits))
    expect("V05: Tбит = 26,000 мкс (BRR/PCLK2), отклонение от 1/38400 около -0,16 %",
           abs(tb_meas - 26.0) < 0.001 and abs(100 * (tb_meas - tb_nom) / tb_nom + 0.16) < 0.005)
    expect("V05: фактическая скорость 38461,54 бит/с (+0,16 %)", abs(f_act - 38461.54) < 0.01)
    expect("V05: длительность кадра 10 бит = 260,00 мкс", abs(frame_meas - 260.0) < 0.001)
    expect("V05: декодирование: старт 0, D0..D7 = 1,0,1,0,0,0,1,0, стоп 1", dec_bits == bits, str(dec_bits))
    expect("V05: все 27 символов ушли на линию PA9 (20 + 5 + 2), TX на выводе",
           len(r["tx_frames"]) == 27 and all(f[3] for f in r["tx_frames"]))

    # ---- c) диагностика: PA9 как обычный GPIO
    r = results["diag_gpio"]
    allfr = [fr for p in r["phases"] for fr in p["frames"]]
    out.append("")
    out.append("=== c) диагностика (вариант 5): PA9 - обычный GPIO ===")
    out.append(f"CRH = 0x{r['gpioa_crh']:08X} (поле PA9 = 0x{(r['gpioa_crh'] >> 4) & 0xF:X}), ODR = 0x{r['gpioa_odr']:04X}, "
               f"BRR = {r['brr']}, CR1 = 0x{r['cr1']:04X}")
    out.append("фронты на выводе PA9 (t мкс, уровень): " + str(r["tx_edges"]))
    out.append(f"кадров, выданных передатчиком USART1: {len(r['tx_frames'])}, из них попало на вывод PA9: "
               f"{sum(1 for f in r['tx_frames'] if f[3])}")
    out.append("терминал (38400) принял кадры: " + ", ".join(
        f"0x{fr['byte']:02X}{' FE' if fr['fe'] else ''}" for fr in allfr))
    out.append("приёмник МК (PA10): " + ", ".join(
        f"0x{f['byte']:02X}({show(f['byte'])}){' FE' if f['fe'] else ''}{' NE' if f['ne'] else ''}" for f in r["rx_frames"]))
    out.append("светодиод PA1: " + str(r["led"]))
    expect("диагностика: CRH.PA9 = 0x2 (выход GPIO push-pull 2 МГц, CNF9 = 00), PA10 = 0x4",
           (r["gpioa_crh"] >> 4) & 0xF == 2 and (r["gpioa_crh"] >> 8) & 0xF == 4, f"CRH=0x{r['gpioa_crh']:08X}")
    expect("диагностика: USART1 включён (BRR = 208, TE/RE/UE), передатчик работает",
           r["brr"] == 208 and r["cr1"] & 0x200C == 0x200C and len(r["tx_frames"]) == 27)
    expect("диагностика: ни один кадр USART1 не попал на вывод PA9", not any(f[3] for f in r["tx_frames"]))
    expect("диагностика: на PA9 один фронт 1 -> 0 при смене режима, далее постоянный 0",
           len(r["tx_edges"]) == 1 and r["tx_edges"][0][1] == 0, str(r["tx_edges"]))
    expect("диагностика: терминал не принял ни одного символа (только обрыв линии: код 0x00 с FE)",
           len(allfr) == 1 and allfr[0]["byte"] == 0 and allfr[0]["fe"], str(allfr))
    expect("диагностика: приёмник МК работает - 'Hello', 'E', 'E' приняты без ошибок",
           "".join(chr(f["byte"]) for f in r["rx_frames"]) == "HelloEE"
           and all(not f["fe"] and not f["ne"] and not f["lost"] for f in r["rx_frames"]))
    expect("диагностика: светодиод реагирует на 'E': 0 -> 1 -> 0", [v for _, v in r["led"]] == [0, 1, 0], str(r["led"]))
    r_ok = results["v05"]
    expect("восстановление: исправная прошивка V05 - терминал получает строку и эхо",
           view(r_ok, "start") == S5 and view(r_ok, "c1") == "E")
    # дополнительно: BRR вдвое меньше
    r2 = results["diag_brr"]
    out.append("")
    out.append("--- дополнительно: BRR уменьшен вдвое (скорость МК ~76923 бит/с), терминал 38400 ---")
    out.append(f"BRR = {r2['brr']}, бит = {r2['tb_us']:.3f} мкс")
    out.append("терминал принял при запуске: " + view(r2, "start") + "; после 'E': " + view(r2, "cmd")
               + "; после 'Hello': " + view(r2, "Hello"))
    for f in r2["rx_frames"]:
        if not f.get("false_start"):
            out.append(f"  приёмник МК: байт 0x{f['byte']:02X}, FE = {int(f['fe'])}, NE = {int(f['ne'])}")
        else:
            out.append(f"  приёмник МК: ложный старт при t = {f['t0']:.1f}")
    expect("BRR/2: BRR = 104, терминал не получает строки запуска", r2["brr"] == 104 and view(r2, "start") != S5)

    # ---- d) прерывание
    out.append("")
    out.append("=== d) приём по прерыванию (листинг 9.6), 38400 8N1, команда 'E' ===")
    for key in ("irq", "irq_15", "irq_20"):
        r = results[key]
        echo = view(r, "burst")
        out.append(f"{key}: послано {r['sent']!r}; эхо: {echo}; rx_overflow = {r['overflow']}, head = {r['head']}, "
                   f"tail = {r['tail']}, rx_error_flags = {r['err_flags']}, макс. заполнение буфера "
                   f"{r['max_fill']}, вызовов обработчика {r['isr_count']}, светодиод {[v for _, v in r['led']]}")
    r = results["irq"]
    expect("IRQ: 8 символов подряд приняты и возвращены без потерь, rx_overflow = 0, буфер пуст",
           view(r, "burst") == "ABCDEFGH" and r["overflow"] == 0 and r["head"] == r["tail"] and r["err_flags"] == 0)
    expect("IRQ: обработчик вызывался 8 раз, светодиод включился от 'E'",
           r["isr_count"] == 8 and [v for _, v in r["led"]] == [0, 1])
    r = results["irq_15"]
    expect("IRQ-15: 15 символов при остановленном главном цикле помещаются в буфер, rx_overflow = 0",
           view(r, "burst") == "ABCDEFGHIJKLMNO" and r["overflow"] == 0 and r["max_fill"] == 15, f"fill={r['max_fill']}")
    r = results["irq_20"]
    expect("IRQ-20: 20 символов -> в буфер вошли 15, rx_overflow = 1, возвращены первые 15",
           view(r, "burst") == "ABCDEFGHIJKLMNO" and r["overflow"] == 1 and r["max_fill"] == 15 and r["isr_count"] == 20,
           f"эхо={view(r, 'burst')} isr={r['isr_count']}")
    out.append("ИТОГ: " + ("все проверки пройдены" if ok else "ЕСТЬ ОШИБКИ"))

    text = "\n".join(out)
    print(text)
    with open(os.path.join(SIM, "run.log"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    summary = dict(
        measure=dict(t_start=t_start, edges=m["edges"], intervals=iv, n_bits=n_bits, per_iv=per_iv, tb_meas=tb_meas,
                     tb_nom=tb_nom, frame_meas=frame_meas, period=period, f_act=f_act,
                     dev_speed_pct=100 * (f_act - BAUD_V) / BAUD_V, dev_tb_pct=100 * (tb_meas - tb_nom) / tb_nom,
                     dec_bits=dec_bits))
    rb = results["base"]
    mb = measure_frame(rb, 0x41)
    tbb = (mb["edges"][-1][0] - mb["edges"][0][0]) / 9
    summary["measure_base"] = dict(tb_meas=tbb, tb_nom=1e6 / 9600, frame_meas=mb["t_end"] - mb["t_start"],
                                   f_act=1e6 / tbb, dev_speed_pct=100 * (1e6 / tbb - 9600) / 9600,
                                   dev_tb_pct=100 * (tbb - 1e6 / 9600) / (1e6 / 9600))
    with open(os.path.join(SIM, "results.json"), "w", encoding="utf-8") as f:
        json.dump(dict(scenarios=results, **summary), f, ensure_ascii=False, indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
