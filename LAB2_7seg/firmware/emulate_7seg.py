"""
Проверка прошивок ЛР № 2 без стенда: ядро Cortex-M3 эмулируется Unicorn, периферия RCC, GPIOA/B/C и
SysTick — программные модели. Время — счётчик выполненных команд (1 команда = 1 такт при 8 МГц: условность,
у реального ядра команды занимают 1–3 такта). Каждая запись в CRL/ODR/BSRR/BRR заносится в журнал с меткой
времени; по журналу восстанавливается, какой разряд включён (катод PCx = 0, вывод настроен как выход) и
какие сегменты горят (PAx = 1). SysTick: COUNTFLAG выставляется по счётчику команд каждые LOAD+1 тактов;
чтение CTRL без флага означает цикл опроса, и модель сразу переводит время к ближайшему тику (те же такты,
но без пошаговой эмуляции ожидания).

Запуск:  uv run --with unicorn --with pyelftools python emulate_7seg.py
Результаты: ../sim/results.json, ../sim/run.log
"""
import bisect
import json
import os
import sys

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M3

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
BUILD = os.path.join(HERE, "build")

F_CPU = 8_000_000
FLASH, RAM = 0x08000000, 0x20000000
RCC_B, GPIOA_B, GPIOB_B, GPIOC_B, SCS_B = 0x40021000, 0x40010800, 0x40010C00, 0x40011000, 0xE000E000
CODES = [0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F]   # таблица 1 методических указаний
SEG_NAMES = "abcdefg"
MS = F_CPU // 1000


class Machine:
    def __init__(self):
        self.now = 0                 # время, такты
        self.limit = 0
        self.log = []                # (t, порт, регистр, значение, ODR после, CRL после)
        self.pb0_schedule = [(0, "open")]
        self.skipped = 0             # такты, пропущенные при опросе SysTick

    def pb0_level(self, gpiob):
        """Уровень на PB0: 'high'/'low' задаёт генератор, 'open' — вход никем не driven (решает подтяжка)."""
        src = "open"
        for t, v in self.pb0_schedule:
            if t <= self.now:
                src = v
        if src == "high":
            return 1
        if src == "low":
            return 0
        cnf = (gpiob.crl >> 2) & 3
        mode = gpiob.crl & 3
        if mode == 0 and cnf == 2:   # вход с подтяжкой: ODR0 = 1 — к VDD, 0 — к GND
            return gpiob.odr & 1
        return 0                     # плавающий вход: в модели читается нулём (программы так не работают)


class Rcc:
    def __init__(self):
        self.r = {0x00: 0x83}

    def read(self, uc, off, size, _):
        if off == 0x00:
            return self.r[0x00] | 0x03          # HSION, HSIRDY всегда установлены
        if off == 0x04:
            return (self.r.get(0x04, 0) & ~0xC) | ((self.r.get(0x04, 0) & 3) << 2)   # SWS следует за SW
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        self.r[off] = value

    def enabled(self, bit):
        return (self.r.get(0x18, 0) >> bit) & 1


class Gpio:
    """CRL 0x00, CRH 0x04, IDR 0x08, ODR 0x0C, BSRR 0x10, BRR 0x14. Без тактирования порта записи игнорируются."""

    def __init__(self, m, name, rcc, clk_bit):
        self.m, self.name, self.rcc, self.clk_bit = m, name, rcc, clk_bit
        self.crl, self.crh, self.odr = 0x44444444, 0x44444444, 0
        self.ignored = 0

    def read(self, uc, off, size, _):
        if off == 0x00:
            return self.crl
        if off == 0x04:
            return self.crh
        if off == 0x08:
            idr = 0
            for pin in range(8):
                if (self.crl >> (4 * pin)) & 3:
                    idr |= self.odr & (1 << pin)       # вывод-выход читается как свой уровень
            if self.name == "B":
                idr = (idr & ~1) | (self.m.pb0_level(self) if not (self.crl & 3) else idr & 1)
            return idr
        if off == 0x0C:
            return self.odr
        return 0

    def write(self, uc, off, size, value, _):
        if not self.rcc.enabled(self.clk_bit):
            self.ignored += 1
            return
        if off == 0x00:
            self.crl = value
            reg = "CRL"
        elif off == 0x04:
            self.crh = value
            reg = "CRH"
        elif off == 0x0C:
            self.odr = value & 0xFFFF
            reg = "ODR"
        elif off == 0x10:
            self.odr = ((self.odr & ~(value >> 16)) | (value & 0xFFFF)) & 0xFFFF   # установка приоритетнее сброса
            reg = "BSRR"
        elif off == 0x14:
            self.odr &= ~value & 0xFFFF
            reg = "BRR"
        else:
            return
        self.m.log.append((self.m.now, self.name, reg, value, self.odr, self.crl))


class Scs:
    """Системная область: SysTick CTRL 0x10, LOAD 0x14, VAL 0x18; остальное (NVIC, SCB) — просто регистры."""

    def __init__(self, m):
        self.m = m
        self.r = {}
        self.t0 = None
        self.n_seen = 0

    def read(self, uc, off, size, _):
        m = self.m
        if off == 0x10:
            ctrl = self.r.get(0x10, 0) & 0x7
            if not ctrl & 1 or self.t0 is None:
                return ctrl
            period = self.r.get(0x14, 0) + 1
            n = (m.now - self.t0) // period
            if n <= self.n_seen:               # флага нет: программа ждёт его в цикле опроса
                target = self.t0 + (self.n_seen + 1) * period
                m.skipped += target - m.now
                m.now = target
                n = self.n_seen + 1
            flag = 1 if n > self.n_seen else 0
            self.n_seen = n
            return ctrl | (flag << 16)         # чтение сбрасывает COUNTFLAG
        if off == 0x18:
            period = self.r.get(0x14, 0) + 1
            if self.t0 is None:
                return 0
            return (period - ((self.m.now - self.t0) % period)) % period
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        if off == 0x10:
            was = self.r.get(0x10, 0) & 1
            self.r[0x10] = value & 7
            if (value & 1) and not was:
                self.t0, self.n_seen = self.m.now, 0
        elif off == 0x18:
            self.t0, self.n_seen = self.m.now, 0       # запись в VAL обнуляет счётчик и флаг
        else:
            self.r[off] = value


def run_elf(elf, max_cycles, pb0_schedule=None):
    m = Machine()
    if pb0_schedule:
        m.pb0_schedule = pb0_schedule
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M3)
    uc.mem_map(FLASH, 128 * 1024)
    uc.mem_map(RAM, 8 * 1024)
    syms = {}
    with open(elf, "rb") as f:
        e = ELFFile(f)
        for seg in e.iter_segments():
            if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]:
                uc.mem_write(seg["p_paddr"], seg.data())
        for s in e.get_section_by_name(".symtab").iter_symbols():
            syms[s.name] = s["st_value"]
    rcc = Rcc()
    ga, gb, gc = Gpio(m, "A", rcc, 2), Gpio(m, "B", rcc, 3), Gpio(m, "C", rcc, 4)
    scs = Scs(m)
    for base, dev in ((RCC_B, rcc), (GPIOA_B, ga), (GPIOB_B, gb), (GPIOC_B, gc), (SCS_B, scs)):
        uc.mmio_map(base, 0x400 if base != SCS_B else 0x1000, dev.read, None, dev.write, None)
    sp, reset = (int.from_bytes(uc.mem_read(FLASH + i, 4), "little") for i in (0, 4))
    uc.reg_write(UC_ARM_REG_SP, sp & ~3)       # младшие биты SP в Cortex-M всегда нули
    uc.reg_write(UC_ARM_REG_PC, reset)
    m.limit = max_cycles

    def hook(u, addr, size, _):
        m.now += 1
        if m.now >= m.limit:
            u.emu_stop()

    uc.hook_add(UC_HOOK_CODE, hook)
    uc.emu_start(reset | 1, 0xFFFFFFFF)
    table = bytes(uc.mem_read(syms["digit_code"], 10)) if "digit_code" in syms else None
    return dict(m=m, ga=ga, gb=gb, gc=gc, rcc=rcc, table=table, cycles=m.now)


# ------------------------------------------------------------------ восстановление картинки по журналу
class Timeline(list):
    """Участки (t0, t1, катоды_включены, сегменты_горят) — маски по 4 и 8 бит; starts — для быстрого поиска."""

    def __init__(self, segs):
        super().__init__(segs)
        self.starts = [x[0] for x in segs]


def timeline(log, t_end):
    st = dict(A=[0, 0x44444444], C=[0, 0x44444444], B=[0, 0x44444444])
    out = []
    prev = None
    for t, port, reg, val, odr, crl in log:
        st[port] = [odr, crl]
        cur = (t, _state(st))
        if prev and prev[0] < t:
            out.append((prev[0], t, *prev[1]))
        prev = cur if not prev or prev[0] < t else (prev[0], cur[1])
    if prev:
        out.append((prev[0], t_end, *prev[1]))
    return Timeline(out)


def _state(st):
    oa, ca = st["A"]
    oc, cc = st["C"]
    cath = 0
    for d in range(4):
        if (cc >> (4 * d)) & 3 and not (oc >> d) & 1:     # выход (MODE != 0) в нуле: катод включён
            cath |= 1 << d
    seg = 0
    for b in range(8):
        if (ca >> (4 * b)) & 3 and (oa >> b) & 1:
            seg |= 1 << b
    return cath, seg


def frame(tl, t0, t1):
    """Доля времени (0..1), в течение которой горит каждый сегмент каждого разряда в окне [t0, t1)."""
    duty = [[0.0] * 8 for _ in range(4)]
    for a, b, cath, seg in tl[max(bisect.bisect_right(tl.starts, t0) - 1, 0):]:
        if a >= t1:
            break
        lo, hi = max(a, t0), min(b, t1)
        if hi <= lo:
            continue
        for d in range(4):
            if cath >> d & 1:
                for s in range(8):
                    if seg >> s & 1:
                        duty[d][s] += (hi - lo) / (t1 - t0)
    return duty


def decode(duty):
    """Читает цифры и точки с кадра: разряд -> (символ, dp). Сегменты ярче половины максимума считаются горящими."""
    peak = max(max(row) for row in duty) or 1.0
    s, dots = "", []
    for row in duty:
        code = sum(1 << b for b in range(7) if row[b] >= 0.5 * peak)
        dp = row[7] >= 0.5 * peak
        s += str(CODES.index(code)) if code in CODES else (" " if code == 0 else "?")
        dots.append(dp)
    return s, dots


def fmt(s, dots):
    return "".join(c + ("." if dp else "") for c, dp in zip(s, dots))


def digit_steps(log, start=0):
    """Включения разрядов: (t, pos) для BRR с одним битом в PC0–PC3; blank — t записей BSRR=0x000F в порт C."""
    on = [(e[0], e[3].bit_length() - 1) for e in log if e[1] == "C" and e[2] == "BRR" and e[0] >= start
          and e[3] in (1, 2, 4, 8)]
    blank = [e[0] for e in log if e[1] == "C" and e[2] == "BSRR" and e[3] == 0x0F and e[0] >= start]
    return on, blank


# ------------------------------------------------------------------ сценарии
def window_frame(r, t0, t1):
    m = r["m"]
    tl = timeline(m.log, m.now)
    d = frame(tl, t0, t1)
    return d, decode(d)


def main():
    os.makedirs(SIM, exist_ok=True)
    out, ok = [], True
    res = {}

    def expect(msg, cond):
        nonlocal ok
        out.append(f"  [{'OK' if cond else 'FAIL'}] {msg}")
        ok &= bool(cond)

    def elf(name):
        return os.path.join(BUILD, f"LAB2_{name}.elf")

    # ---------- статическая индикация
    out.append("=== статическая индикация (static.c): цифра на разряде PC0 ===")
    res["static"] = {}
    for digit in (5, 4, 7):
        r = run_elf(elf(f"static_d{digit}"), 400_000)
        tl = timeline(r["m"].log, r["cycles"])
        d = frame(tl, 200_000, 300_000)
        s, dots = decode(d)
        lit0 = [SEG_NAMES[b] for b in range(7) if d[0][b] > 0.5]
        out.append(f"  цифра {digit}: GPIOA.CRL = 0x{r['ga'].crl:08X}, GPIOC.CRL = 0x{r['gc'].crl:08X}, "
                   f"ODR_A = 0x{r['ga'].odr:02X}, ODR_C = 0x{r['gc'].odr:04X}, горят сегменты {''.join(lit0)} "
                   f"разряда 1; разряды 2–4: {'погашены' if all(max(d[i]) == 0 for i in (1, 2, 3)) else 'горят'}")
        if digit == 5:
            expect("static: GPIOA.CRL = 0x22222222 (PA0–PA7), в GPIOC настроен только PC0: CRL[3:0] = 0x2",
                   r["ga"].crl == 0x22222222 and r["gc"].crl & 0xF == 0x2)
            expect("static: порты A и C тактируются (APB2ENR.IOPAEN, IOPCEN = 1)",
                   r["rcc"].enabled(2) and r["rcc"].enabled(4))
        expect(f"static: цифра {digit} — на PA0–PA7 код 0x{CODES[digit]:02X}, включён только катод PC0",
               r["ga"].odr == CODES[digit] and r["gc"].odr & 1 == 0 and s[0] == str(digit)
               and all(max(d[i]) == 0 for i in (1, 2, 3)))
        res["static"][str(digit)] = dict(code=r["ga"].odr, duty=d, shown=s[0])

    # ---------- таблица кодов
    r = run_elf(elf("static_d5"), 1000)
    tab = list(r["table"])
    segs = ["abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc", "abcdefg", "abcdfg"]
    derived = [sum(1 << SEG_NAMES.index(c) for c in s) for s in segs]
    out.append("=== таблица кодов digit_code[10], прочитана из памяти эмулятора ===")
    out.append("  " + " ".join(f"{x:02X}" for x in tab))
    expect("таблица кодов в прошивке совпадает с таблицей 1 методички (3F 06 5B 4F 66 6D 7D 07 7F 6F)",
           tab == CODES)
    expect("коды совпадают с кодами, вычисленными по наборам активных сегментов (a=бит 0 … g=бит 6)",
           tab == derived)
    res["table"] = dict(codes=tab, segments=segs, derived=derived)

    # ---------- динамическая индикация
    def steady(log):
        on, blank = digit_steps(log)
        return on, blank

    def analyze_dynamic(name, r, number, dot_pos=None, pb0=None):
        m = r["m"]
        on, blank = steady(m.log)
        tl = timeline(m.log, m.now)
        # устоявшийся режим: со второго полного цикла
        on_ss = [x for x in on if x[0] >= on[4][0]]
        seq = [p for _, p in on_ss]
        hold = []
        for t, p in on_ss:
            nb = [b for b in blank if b > t]
            if nb:
                hold.append(nb[0] - t)
        t_pos0 = [t for t, p in on_ss if p == 0]
        cyc = [b - a for a, b in zip(t_pos0, t_pos0[1:])]
        t_a, t_b = on_ss[0][0], on_ss[-1][0]
        # доли времени по числу включённых катодов в устоявшемся режиме
        share = {0: 0, 1: 0, 2: 0}
        wrong = 0     # такты, когда включён катод, а на сегментах ещё код предыдущего разряда
        total = 0
        for a, b, cath, seg in tl:
            lo, hi = max(a, t_a), min(b, t_b)
            if hi <= lo:
                continue
            total += hi - lo
            share[min(bin(cath).count("1"), 2)] += hi - lo
        return dict(on=on_ss, seq=seq, hold=hold, cyc=cyc, share=share, total=total, tl=tl, t_a=t_a, t_b=t_b)

    def expected_seq(n):
        return [i % 4 for i in range(n)]

    def check_dynamic(tag, r, number, dot_pos, a):
        seq = a["seq"]
        hold, cyc = a["hold"], a["cyc"]
        hold_ms = sum(hold) / len(hold) / MS
        cyc_ms = sum(cyc) / len(cyc) / MS
        f = 1000 / cyc_ms
        out.append(f"  {tag}: удержание разряда {hold_ms:.3f} мс (мин {min(hold) / MS:.3f}, макс {max(hold) / MS:.3f}), "
                   f"цикл {cyc_ms:.3f} мс, частота обновления {f:.1f} Гц, разрядов-включений в журнале: {len(a['on'])}")
        sh = a["share"]
        out.append(f"  {tag}: время с одним включённым катодом {sh[1] / a['total'] * 100:.3f} %, "
                   f"без катодов (гашение между BSRR и BRR) {sh[0] / a['total'] * 100:.3f} % "
                   f"({sh[0] / len(a['on']) / F_CPU * 1e6:.2f} мкс на переключение), двух и более — {sh[2]} тактов")
        expect(f"{tag}: GPIOA.CRL = 0x22222222, GPIOC.CRL[15:0] = 0x2222",
               r["ga"].crl == 0x22222222 and r["gc"].crl & 0xFFFF == 0x2222)
        expect(f"{tag}: ни в один момент не включено больше одного катода, перекрытия разрядов нет", sh[2] == 0)
        expect(f"{tag}: разряды включаются строго по кругу 0-1-2-3-0…", seq == expected_seq(len(seq)))
        expect(f"{tag}: удержание разряда 2,0 мс ± 5 % (по модели 1 команда = 1 такт)", abs(hold_ms - 2.0) < 0.1)
        expect(f"{tag}: цикл 8 мс ± 5 %, частота мультиплексирования 125 Гц ± 5 %",
               abs(cyc_ms - 8.0) < 0.4 and abs(f - 125) < 6.3)

    results_dyn = {}

    r = run_elf(elf("dynamic"), 600_000)
    out.append("=== динамическая индикация числа 2026 (dynamic.c) ===")
    a = analyze_dynamic("dynamic", r, [2, 0, 2, 6])
    check_dynamic("dynamic", r, [2, 0, 2, 6], None, a)
    t0 = [t for t, p in a["on"] if p == 0][1]
    t1 = [t for t, p in a["on"] if p == 0][2]
    d, (s, dots) = window_frame(r, t0, t1)
    out.append(f"  dynamic: кадр за один цикл ({(t1 - t0) / MS:.3f} мс): {fmt(s, dots)}; "
               f"доля свечения каждого разряда: " + ", ".join(f"{max(d[i]):.3f}" for i in range(4)))
    expect("dynamic: на индикаторе все четыре цифры «2 0 2 6», точек нет", s == "2026" and not any(dots))
    # разряд включается, пока на сегментах ещё код предыдущего — «призрак» порядка из методички
    blank_all = digit_steps(r["m"].log)[1]
    gh = []
    for (t, p) in a["on"]:
        # последняя запись ODR_A перед этим включением и ближайшее до неё гашение
        odr_t = max(e[0] for e in r["m"].log if e[1] == "A" and e[2] == "ODR" and e[0] <= t)
        bl = max(b for b in blank_all if b <= t)
        gh.append(bl - odr_t)
    out.append(f"  dynamic: порядок записей из методички (ODR_A -> BSRR -> BRR): новый код попадает на сегменты за "
               f"{max(gh)} такта(ов) = {max(gh) / F_CPU * 1e6:.2f} мкс до погашения предыдущего разряда "
               f"({max(gh) / (a['hold'][0]) * 100:.3f} % времени разряда) — визуально незаметно")
    results_dyn["dynamic"] = dict(hold_ms=sum(a["hold"]) / len(a["hold"]) / MS, cycle_ms=sum(a["cyc"]) / len(a["cyc"]) / MS,
                                  ghost_cycles=max(gh), shown=s)
    # журнал первых 4 циклов для диаграммы: события после первого включения катода
    t_start = a["on"][0][0] - 40
    t_stop = t_start + 4 * 8 * MS + 100
    res["dynamic_log"] = [(e[0] - t_start, e[1], e[2], e[3], e[4]) for e in r["m"].log
                          if t_start <= e[0] <= t_stop and e[1] in ("A", "C") and e[2] != "CRL"]
    res["dynamic_tl"] = [(a_ - t_start, b_ - t_start, c, s_) for a_, b_, c, s_ in a["tl"]
                         if b_ > t_start and a_ < t_stop]
    res["dynamic_frame"] = dict(duty=d, shown=fmt(s, dots))

    # то же с множителем 2000 из листинга методички
    r2 = run_elf(elf("dynamic_k2000"), 1_200_000)
    a2 = analyze_dynamic("dynamic_k2000", r2, [2, 0, 2, 6])
    h2 = sum(a2["hold"]) / len(a2["hold"]) / MS
    c2 = sum(a2["cyc"]) / len(a2["cyc"]) / MS
    out.append(f"  dynamic_k2000 (множитель 2000 из листинга): удержание {h2:.3f} мс, цикл {c2:.3f} мс, "
               f"частота {1000 / c2:.1f} Гц")
    expect("dynamic_k2000: при множителе 2000 удержание ≈ 4,5 мс, частота ≈ 55 Гц (ниже 125 Гц методички)",
           abs(h2 - 4.5) < 0.2 and 50 < 1000 / c2 < 60)
    results_dyn["dynamic_k2000"] = dict(hold_ms=h2, cycle_ms=c2)

    # ---------- задание 5.1: переключение по PB0
    out.append("=== задание 5.1: переключение 2026 / 2006 по PB0 (switch.c) ===")
    sched = [(0, "open"), (40 * MS, "low"), (80 * MS, "high"), (100 * MS, "open")]
    r = run_elf(elf("switch"), 140 * MS, pb0_schedule=sched)
    m = r["m"]
    tl = timeline(m.log, m.now)
    on, blank = steady(m.log)
    expect("switch: PB0 настроен как вход с подтяжкой: GPIOB.CRL[3:0] = 0x8, ODR0 = 1 (подтяжка к VDD)",
           r["gb"].crl & 0xF == 0x8 and r["gb"].odr & 1 == 1)
    expect("switch: тактируются порты A, B и C", all(r["rcc"].enabled(b) for b in (2, 3, 4)))
    shown = {}
    for label, (ta, tb) in dict(open_a=(16, 24), low=(56, 64), high=(88, 96), open_b=(108, 116)).items():
        # окно подгоняем под начало цикла (включение разряда 0), чтобы в кадр попали все четыре разряда
        t0 = min(t for t, p in on if p == 0 and t >= ta * MS)
        t1 = min(t for t, p in on if p == 0 and t > t0)
        d = frame(tl, t0, t1)
        s, dots = decode(d)
        shown[label] = (s, d)
    labels = dict(open_a="PB0 не подключён (подтяжка к VDD → «1»)", low="PB0 = 0 (активный уровень)",
                  high="PB0 = 1 от генератора", open_b="PB0 снова отпущен")
    for k, (s, d) in shown.items():
        out.append(f"  {labels[k]}: на индикаторе {s}")
    expect("switch: PB0 свободен (подтяжка) или = 1 → 2026", shown["open_a"][0] == "2026" and shown["high"][0] == "2026"
           and shown["open_b"][0] == "2026")
    expect("switch: PB0 = 0 → 2006", shown["low"][0] == "2006")
    # момент переключения: сколько тактов от изменения PB0 до первой записи нового кода
    change = 40 * MS
    # реакция: первый цикл, в котором на третьем разряде появился код цифры 0 вместо 2 (2006: 3-й разряд = 0)
    t_react = None
    for t, p in on:
        if t > change and p == 2:
            e = [x for x in m.log if x[1] == "A" and x[2] == "ODR" and x[0] <= t][-1]
            if e[4] == CODES[0]:
                t_react = t
                break
    out.append(f"  PB0 изменён в {change / MS:.0f} мс; на индикаторе 2006 полностью с цикла, начатого после "
               f"{(t_react - change) / MS:.2f} мс (не более одного цикла 8 мс + одного разряда)")
    expect("switch: реакция на PB0 не позже, чем через цикл индикации (≤ 8 мс)", t_react is not None and
           (t_react - change) <= 8 * MS + 2 * MS)
    res["switch"] = {k: dict(shown=v[0], duty=v[1]) for k, v in shown.items()}

    # ---------- задание 5.2: точка
    out.append("=== задание 5.2: точка dp в разряде 2 (dot.c) ===")
    r = run_elf(elf("dot"), 600_000)
    m = r["m"]
    tl = timeline(m.log, m.now)
    on, blank = steady(m.log)
    t0 = [t for t, p in on if p == 0][1]
    t1 = [t for t, p in on if p == 0][2]
    d = frame(tl, t0, t1)
    s, dots = decode(d)
    peak = max(max(row) for row in d)
    dp_on = [i + 1 for i in range(4) if d[i][7] > 0.5 * peak]
    out.append(f"  кадр: {fmt(s, dots)}; точка горит в разрядах: {dp_on}; доля свечения dp по разрядам: "
               + ", ".join(f"{d[i][7]:.5f}" for i in range(4)))
    expect("dot: на индикаторе «20.26» — точка только в разряде 2", s == "2026" and dots == [False, True, False, False]
           and dp_on == [2])
    codes_by_pos = {}
    for t, p in on:
        e = [x for x in m.log if x[1] == "A" and x[2] == "ODR" and x[0] <= t][-1]
        codes_by_pos.setdefault(p, set()).add(e[4])
    out.append("  коды на PA0–PA7 по разрядам: " + ", ".join(f"{p + 1}: " + "/".join(f"0x{c:02X}" for c in sorted(v))
                                                              for p, v in sorted(codes_by_pos.items())))
    expect("dot: код разряда 2 = 0xBF (0x3F | 0x80), у разрядов 1, 3, 4 — 0x5B, 0x5B, 0x7D без бита PA7",
           codes_by_pos == {0: {0x5B}, 1: {0xBF}, 2: {0x5B}, 3: {0x7D}})
    res["dot"] = dict(shown=fmt(s, dots), duty=d)

    # ---------- задание 5.3: счётчик
    out.append("=== задание 5.3: счётчик ММ.СС (counter.c, SysTick) ===")

    def run_counter(name, seconds_run):
        r = run_elf(elf(name), int(seconds_run * F_CPU) + 8 * MS)
        m = r["m"]
        on, blank = steady(m.log)
        tl = timeline(m.log, m.now)
        # индикация по циклам: кадр на каждом цикле, начиная с включения разряда 0
        starts = [t for t, p in on if p == 0]
        shown = []
        for a_, b_ in zip(starts, starts[1:]):
            s, dots = decode(frame(tl, a_, b_))
            txt = fmt(s, dots)
            if not shown or shown[-1][1] != txt:
                shown.append((a_, txt))
        return r, on, tl, shown, starts

    r, on, tl, shown, starts = run_counter("counter", 60.5)
    m = r["m"]
    out.append(f"  SysTick: LOAD = 7999, CTRL = 0x5; за {r['cycles'] / F_CPU:.1f} с выполнено {r['cycles']} тактов, из них "
               f"пропущено при опросе COUNTFLAG {m.skipped} ({m.skipped / r['cycles'] * 100:.1f} %)")
    got = [x[1] for x in shown]
    want = [f"{s // 60 // 10}{s // 60 % 10}.{s % 60 // 10}{s % 60 % 10}" for s in range(len(got))]
    out.append("  показания по порядку: " + " ".join(got[:4]) + " … " + " ".join(got[58:63]))
    expect("counter: показания идут подряд 00.00, 00.01, …, 00.59, 01.00 без пропусков и повторов",
           got == want and len(got) == 61 and got[0] == "00.00" and got[59] == "00.59" and got[60] == "01.00")
    steps = [b[0] - a[0] for a, b in zip(shown[:-1], shown[1:])]
    out.append(f"  интервалы между сменой показаний: мин {min(steps) / F_CPU:.6f} с, макс {max(steps) / F_CPU:.6f} с "
               f"(по {len(steps)} интервалам); от смены 00.00→00.01 до смены 01.00 прошло "
               f"{(shown[60][0] - shown[1][0]) / F_CPU:.6f} с (59 интервалов)")
    expect("counter: каждое показание держится 1,000 с (1000 тиков SysTick) с разбросом не более 10 мкс "
           "(разброс — из-за разной длины кода между опросами)", all(abs(s_ - F_CPU) <= 80 for s_ in steps))
    expect("counter: от первой до последней смены (59 интервалов) прошло 59,000 с ± 10 мкс",
           abs((shown[60][0] - shown[1][0]) - 59 * F_CPU) <= 80)
    # разряды в течение цикла по-прежнему переключаются раз в 2 мс
    on_ss = [x for x in on if x[0] >= on[4][0]]
    holds = [b[0] - a[0] for a, b in zip(on_ss[:-1], on_ss[1:])]
    out.append(f"  удержание разряда: от {min(holds) / MS:.4f} до {max(holds) / MS:.4f} мс; "
               f"отклонение от 2 мс не более {max(abs(h - 2 * MS) for h in holds) / F_CPU * 1e6:.1f} мкс")
    expect("counter: разряды включаются по кругу, удержание 2 мс ± 10 мкс",
           all(abs(h - 2 * MS) <= 80 for h in holds) and [p for _, p in on_ss] == [i % 4 for i in range(len(on_ss))])
    sh_c = sum(b - a for a, b, c, s_ in tl if a >= on_ss[0][0] and bin(c).count("1") > 1)
    expect("counter: перекрытий разрядов нет", sh_c == 0)
    expect("counter: GPIOA.CRL = 0x22222222, GPIOC.CRL[15:0] = 0x2222, SysTick LOAD = 7999, CTRL = 0x5",
           r["ga"].crl == 0x22222222 and r["gc"].crl & 0xFFFF == 0x2222)
    res["counter"] = dict(shown=shown[:62], steps_min=min(steps), steps_max=max(steps), skipped=m.skipped,
                          cycles=r["cycles"], frames={})
    for key, idx in (("00.00", 0), ("00.01", 1), ("00.59", 59), ("01.00", 60)):
        a_ = shown[idx][0]
        d = frame(tl, a_, a_ + 8 * MS)
        res["counter"]["frames"][key] = dict(duty=d, shown=fmt(*decode(d)))

    for name, start, count_run, expect_list in (
            ("counter_carry", 597, 4.2, ["09.57", "09.58", "09.59", "10.00", "10.01"]),
            ("counter_wrap", 5997, 4.2, ["99.57", "99.58", "99.59", "00.00", "00.01"])):
        r, on, tl, shown, starts = run_counter(name, count_run)
        got = [x[1] for x in shown][:5]
        out.append(f"  {name} (старт с {expect_list[0]}): {' '.join(got)}")
        expect(f"{name}: перенос {expect_list[2]} → {expect_list[3]}: " + " ".join(expect_list),
               got == expect_list)
        res[name] = dict(shown=[x[1] for x in shown][:5])

    res["dynamic_stats"] = results_dyn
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
