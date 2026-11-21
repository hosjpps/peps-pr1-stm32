"""
Проверка прошивок ЛР № 3 без стенда. Ядро Cortex-M3 эмулируется Unicorn (выполняется машинный код из .elf);
RCC, GPIOA/B/C и SysTick — программные модели. Время — счётчик выполненных команд (1 команда = 1 такт при
8 МГц: условность, у реального ядра команды занимают 1–3 такта). Чтение CTRL SysTick без флага означает цикл
опроса, и модель сразу переводит время к ближайшему тику.

Модель входов. Уровень на входном выводе задаёт сценарий (генератор логических уровней): 0, 1 или Z.
  * 0 / 1 — вывод жёстко соединён с GND / +3,3 В, IDR читает 0 / 1 независимо от настройки;
  * Z при включённой подтяжке (CNF = 10): IDR = ODR вывода (1 — подтяжка вверх, 0 — вниз);
  * Z при плавающем входе (CNF = 01): в реальном стенде уровень определяют наводки и утечки и не
    предсказывается. Здесь он заменён МОДЕЛЬЮ НАВОДКИ — псевдослучайной двоичной последовательностью (зерно
    задано, поэтому прогон повторяем). Это иллюстрация, а не измерение; касание провода рукой не моделируется.
Дребезг контакта моделируется серией нечётного числа переключений 0/1 в течение 5 мс.

Запуск:  uv run --with unicorn --with pyelftools python emulate_lab3.py
Результаты: ../sim/results.json, ../sim/run.log
"""
import bisect
import json
import os
import random

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M3

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "..", "sim")
BUILD = os.path.join(HERE, "build")

F_CPU = 8_000_000
MS, US = F_CPU // 1000, F_CPU // 1_000_000
FLASH, RAM = 0x08000000, 0x20000000
RCC_B, GPIOA_B, GPIOB_B, GPIOC_B, SCS_B = 0x40021000, 0x40010800, 0x40010C00, 0x40011000, 0xE000E000
CODES = [0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F]
PICKUP_SEED = 20260
BOUNCE_SEED = 7


# ------------------------------------------------------------------ модели
class Pickup:
    """Модель наводки на плавающий вход: уровень постоянен на отрезках случайной длины (в среднем 0,7 мс,
    не короче 0,1 мс), на каждом отрезке равновероятно 0 или 1."""

    def __init__(self, seed=PICKUP_SEED, mean_us=700, min_us=100):
        self.rng = random.Random(seed)
        self.mean, self.min = mean_us, min_us
        self.t, self.v = [0], [self.rng.randint(0, 1)]

    def _ensure(self, t):
        while self.t[-1] <= t:
            dt = max(self.min, int(self.rng.expovariate(1 / self.mean)))
            self.t.append(self.t[-1] + dt * US)
            self.v.append(self.rng.randint(0, 1))

    def at(self, t):
        self._ensure(t)
        return self.v[bisect.bisect_right(self.t, t) - 1]

    def changes(self, t0, t1):
        self._ensure(t1)
        return [(self.t[i], self.v[i]) for i in range(1, len(self.t)) if t0 <= self.t[i] <= t1 and self.v[i] != self.v[i - 1]]


def bounce(rng, t0_ms, start, end, dur_ms=5.0):
    """Дребезг: нечётное число (3, 5 или 7) переключений за dur_ms мс после момента t0_ms; зазор не менее 0,15 мс."""
    n = rng.choice([3, 5, 7])
    while True:
        ts = sorted(rng.uniform(0.1, dur_ms - 0.1) for _ in range(n))
        if all(b - a >= 0.15 for a, b in zip(ts, ts[1:])):
            break
    out, lvl = [], start
    for t in ts:
        lvl = 1 - lvl
        out.append((t0_ms + t, lvl))
    assert lvl == end
    return out


class Machine:
    def __init__(self, sources):
        self.now = 0
        self.limit = 0
        self.log = []                  # (t, порт, регистр, odr, crl, crh): только записи, менявшие состояние порта
        self.skipped = 0
        self.src = {k: sorted([(round(t * MS), v) for t, v in lst]) for k, lst in sources.items()}
        self.pickup = Pickup()

    def level(self, port, pin, t=None):
        """Состояние генератора на выводе: 0, 1 или 'Z' (в момент t, по умолчанию — сейчас)."""
        t = self.now if t is None else t
        lst = self.src.get((port, pin))
        if not lst:
            return "Z"
        i = bisect.bisect_right([x[0] for x in lst], t) - 1
        return lst[i][1] if i >= 0 else "Z"

    def pin_bit(self, port, pin, crl, crh, odr, t=None):
        """Что прочитает IDR на выводе при заданной конфигурации."""
        t = self.now if t is None else t
        cfg = ((crl if pin < 8 else crh) >> (4 * (pin % 8))) & 0xF
        mode, cnf = cfg & 3, cfg >> 2
        if mode:                                   # выход: IDR показывает уровень на выводе = ODR
            return odr >> pin & 1
        lvl = self.level(port, pin, t)
        if lvl in (0, 1):
            return lvl
        if cnf == 2:                               # вход с подтяжкой: ODR выбирает направление
            return odr >> pin & 1
        if cnf == 1:                               # плавающий вход: модель наводки
            return self.pickup.at(t)
        return 0                                   # аналоговый режим: цифровой вход отключён


class Rcc:
    def __init__(self):
        self.r = {0x00: 0x83}

    def read(self, uc, off, size, _):
        if off == 0x00:
            return self.r[0x00] | 0x03
        if off == 0x04:
            return (self.r.get(0x04, 0) & ~0xC) | ((self.r.get(0x04, 0) & 3) << 2)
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
            if not self.rcc.enabled(self.clk_bit):
                return 0
            idr = 0
            for pin in range(16):
                idr |= self.m.pin_bit(self.name, pin, self.crl, self.crh, self.odr) << pin
            return idr
        if off == 0x0C:
            return self.odr
        return 0

    def write(self, uc, off, size, value, _):
        if not self.rcc.enabled(self.clk_bit):
            self.ignored += 1
            return
        before = (self.odr, self.crl, self.crh)
        if off == 0x00:
            self.crl, reg = value, "CRL"
        elif off == 0x04:
            self.crh, reg = value, "CRH"
        elif off == 0x0C:
            self.odr, reg = value & 0xFFFF, "ODR"
        elif off == 0x10:
            self.odr, reg = ((self.odr & ~(value >> 16)) | (value & 0xFFFF)) & 0xFFFF, "BSRR"
        elif off == 0x14:
            self.odr, reg = self.odr & ~value & 0xFFFF, "BRR"
        else:
            return
        if (self.odr, self.crl, self.crh) != before or not self.m.log:
            self.m.log.append((self.m.now, self.name, reg, self.odr, self.crl, self.crh))


class Scs:
    """SysTick CTRL 0x10, LOAD 0x14, VAL 0x18. Чтение CTRL сбрасывает COUNTFLAG; если флага нет — программа ждёт
    его в цикле опроса, и время переводится к ближайшему тику."""

    def __init__(self, m):
        self.m, self.r, self.t0, self.n_seen = m, {}, None, 0

    def read(self, uc, off, size, _):
        m = self.m
        if off == 0x10:
            ctrl = self.r.get(0x10, 0) & 0x7
            if not ctrl & 1 or self.t0 is None:
                return ctrl
            period = self.r.get(0x14, 0) + 1
            n = (m.now - self.t0) // period
            if n <= self.n_seen:
                target = self.t0 + (self.n_seen + 1) * period
                m.skipped += target - m.now
                m.now = target
                n = self.n_seen + 1
            flag = 1 if n > self.n_seen else 0
            self.n_seen = n
            return ctrl | (flag << 16)
        if off == 0x18:
            period = self.r.get(0x14, 0) + 1
            return 0 if self.t0 is None else (period - ((m.now - self.t0) % period)) % period
        return self.r.get(off, 0)

    def write(self, uc, off, size, value, _):
        if off == 0x10:
            was = self.r.get(0x10, 0) & 1
            self.r[0x10] = value & 7
            if (value & 1) and not was:
                self.t0, self.n_seen = self.m.now, 0
        elif off == 0x18:
            self.t0, self.n_seen = self.m.now, 0
        else:
            self.r[off] = value


def run_elf(name, sources, t_end_ms):
    m = Machine(sources)
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M3)
    uc.mem_map(FLASH, 128 * 1024)
    uc.mem_map(RAM, 8 * 1024)
    syms = {}
    with open(os.path.join(BUILD, f"LAB3_{name}.elf"), "rb") as f:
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
    uc.reg_write(UC_ARM_REG_SP, sp & ~3)
    uc.reg_write(UC_ARM_REG_PC, reset)
    m.limit = round(t_end_ms * MS)

    def hook(u, addr, size, _):
        m.now += 1
        if m.now >= m.limit:
            u.emu_stop()

    uc.hook_add(UC_HOOK_CODE, hook)
    uc.emu_start(reset | 1, 0xFFFFFFFF)
    table = bytes(uc.mem_read(syms["digit_code"], 10)) if "digit_code" in syms else None
    return dict(m=m, ga=ga, gb=gb, gc=gc, rcc=rcc, table=table, cycles=m.now)


# ------------------------------------------------------------------ восстановление картинки по журналу
def port_state(m, port, t):
    """(odr, crl, crh) порта в момент t по журналу."""
    st = (0, 0x44444444, 0x44444444)
    for e in m.log:
        if e[1] == port:
            if e[0] > t:
                break
            st = e[3:]
    return st


def changes(m, port):
    return [e for e in m.log if e[1] == port]


def display_state(sa, sc):
    """Катоды PC0–PC3 (выход, уровень «0» — включён) и сегменты PA0–PA7 (выход, уровень «1» — горит)."""
    cath = sum(1 << d for d in range(4) if (sc[1] >> (4 * d)) & 3 and not (sc[0] >> d) & 1)
    seg = sum(1 << b for b in range(8) if (sa[1] >> (4 * b)) & 3 and (sa[0] >> b) & 1)
    return cath, seg


def timeline(m, t_a, t_b):
    """Участки (t0, t1, катоды, сегменты) на отрезке [t_a, t_b]."""
    pts = {t_a, t_b}
    for e in m.log:
        if e[1] in "AC" and t_a < e[0] < t_b:
            pts.add(e[0])
    pts = sorted(pts)
    sa, sc = port_state(m, "A", t_a), port_state(m, "C", t_a)
    out, ia, ic = [], 0, 0
    la, lc = changes(m, "A"), changes(m, "C")
    for t0, t1 in zip(pts, pts[1:]):
        while ia < len(la) and la[ia][0] <= t0:
            sa = la[ia][3:]
            ia += 1
        while ic < len(lc) and lc[ic][0] <= t0:
            sc = lc[ic][3:]
            ic += 1
        out.append((t0, t1, *display_state(sa, sc)))
    return out


def frame(tl, t0, t1):
    """Доля времени (0..1), в течение которой горит каждый сегмент каждого разряда в окне [t0, t1)."""
    duty = [[0.0] * 8 for _ in range(4)]
    for a, b, cath, seg in tl:
        lo, hi = max(a, t0), min(b, t1)
        if hi <= lo:
            continue
        for d in range(4):
            if cath >> d & 1:
                for s in range(8):
                    if seg >> s & 1:
                        duty[d][s] += (hi - lo) / (t1 - t0)
    return duty


def decode(duty, ndig):
    """Читает цифры с кадра: слева направо PC0 … PC(ndig-1) (PC0 — левый разряд, как в ЛР № 2); нет свечения — пробел."""
    peak = max(max(row) for row in duty) or 1.0
    s = ""
    for d in range(ndig):
        code = sum(1 << b for b in range(7) if duty[d][b] >= 0.5 * peak and duty[d][b] > 0)
        s += str(CODES.index(code)) if code in CODES else (" " if code == 0 else "?")
    return s


def shown(m, t0, t1, ndig):
    tl = timeline(m, t0, t1)
    d = frame(tl, t0, t1)
    return decode(d, ndig), d


def hold_stats(m, t0, t1):
    """Удержание разрядов и период обновления по участкам с одним включённым катодом."""
    tl = timeline(m, t0, t1)
    holds, starts, overlap = [], {}, 0
    for a, b, cath, seg in tl:
        if bin(cath).count("1") >= 2:
            overlap += b - a
        if bin(cath).count("1") == 1 and a > t0 and b < t1:      # участки, обрезанные краями окна, не учитываются
            holds.append(b - a)
            starts.setdefault(cath, []).append(a)
    cyc = []
    for lst in starts.values():
        cyc += [y - x for x, y in zip(lst, lst[1:])]
    return holds, cyc, overlap


def led_trace(m, pin=1):
    """Изменения состояния светодиода на PAпин: [(t, 0/1)]; пока вывод не стал выходом, светодиод погашен."""
    out, prev = [(0, 0)], 0
    for e in changes(m, "A"):
        on = int(bool((e[4] >> (4 * pin)) & 3) and bool(e[3] >> pin & 1))
        if on != prev:
            out.append((e[0], on))
            prev = on
    return out


def led_at(trace, t):
    i = bisect.bisect_right([x[0] for x in trace], t) - 1
    return trace[i][1]


def pin_trace(m, port, pin, g, t0, t1):
    """Что видит вход (по модели) на отрезке: [(t, 0/1)] — в точках смены источника и модели наводки."""
    bnd = {t0}
    lst = m.src.get((port, pin), [])
    bnd |= {t for t, _ in lst if t0 <= t <= t1}
    bnd |= {t for t, _ in m.pickup.changes(t0, t1)}
    out, prev = [], None
    for t in sorted(bnd):
        v = m.pin_bit(port, pin, g.crl, g.crh, g.odr, t)
        if v != prev:
            out.append((t, v))
            prev = v
    return out


# ------------------------------------------------------------------ сценарии
def main():
    os.makedirs(SIM, exist_ok=True)
    out, ok = [], True
    res = {}

    def expect(msg, cond):
        nonlocal ok
        out.append(f"  [{'OK' if cond else 'FAIL'}] {msg}")
        ok &= bool(cond)

    def us(t):
        return t / US

    # ========== 1. led_input / led_pulldown / led_floating: светодиод по уровню на PA0, состояния 0, 1, Z
    steps = [(0, 0), (10, 1), (20, "Z"), (30, 0), (40, "Z"), (50, 1)]
    names_lvl = {0: "0", 1: "1", "Z": "Z"}
    res["led"] = {}
    for prog, title in (("led_input", "PA0 — вход с подтяжкой вверх (ODR0 = 1)"),
                        ("led_pulldown", "PA0 — вход с подтяжкой вниз (ODR0 = 0)"),
                        ("led_floating", "PA0 — плавающий вход (CNF = 01)")):
        out.append(f"=== {prog}.c: {title} ===")
        r = run_elf(prog, {("A", 0): steps}, 60)
        m, ga = r["m"], r["ga"]
        lt = led_trace(m)
        out.append(f"  GPIOA.CRL = 0x{ga.crl:08X}, ODR0 = {ga.odr & 1}; изменений состояния светодиода за 60 мс: {len(lt) - 1}")
        expect(f"{prog}: порт A тактируется (APB2ENR.IOPAEN = 1)", r["rcc"].enabled(2))
        if prog == "led_floating":
            expect(f"{prog}: CRL[7:0] = 0x24: PA1 — выход push-pull 2 МГц (0x2), PA0 — плавающий вход (0x4)", ga.crl & 0xFF == 0x24)
        else:
            expect(f"{prog}: CRL[7:0] = 0x28: PA1 — выход push-pull 2 МГц (0x2), PA0 — вход с подтяжкой (0x8, CNF = 10, MODE = 00)",
                   ga.crl & 0xFF == 0x28)
            expect(f"{prog}: ODR0 = {1 if prog == 'led_input' else 0} — подтяжка {'вверх' if prog == 'led_input' else 'вниз'}",
                   ga.odr & 1 == (1 if prog == "led_input" else 0))
        pin_cfg = dict(crl=ga.crl, crh=ga.crh, odr=ga.odr)
        seg_res = []
        for i, (t0, lvl) in enumerate(steps):
            t1 = steps[i + 1][0] if i + 1 < len(steps) else 60
            ta, tb = (t0 + 1) * MS, (t1 - 0.5) * MS
            if lvl in (0, 1):
                want = 1 if lvl == 0 else 0
                got = {led_at(lt, t) for t in range(int(ta), int(tb), 100)}
                expect(f"{prog}: генератор = {lvl}: светодиод {'горит' if want else 'погашен'} на всём отрезке {t0}–{t1} мс",
                       got == {want})
            elif prog != "led_floating":
                pull = 1 if prog == "led_input" else 0
                want = 1 if pull == 0 else 0
                got = {led_at(lt, t) for t in range(int(ta), int(tb), 100)}
                expect(f"{prog}: генератор = Z, подтяжка {'вверх' if pull else 'вниз'}: IDR = {pull}, светодиод "
                       f"{'горит' if want else 'погашен'} постоянно ({t0}–{t1} мс)", got == {want})
            else:
                pk = m.pickup
                ch = [t for t, _ in pk.changes(t0 * MS, t1 * MS)]
                bad = n = 0
                states = set()
                for t in range(int(ta), int(tb), 37):
                    if any(abs(t - c) < 10 * US for c in ch):
                        continue
                    n += 1
                    want = 1 if pk.at(t) == 0 else 0
                    states.add(led_at(lt, t))
                    bad += led_at(lt, t) != want
                nchg = sum(1 for tt, _ in lt[1:] if t0 * MS <= tt < t1 * MS)
                out.append(f"  {prog}: Z на {t0}–{t1} мс: модель наводки меняла уровень {len(ch)} раз, светодиод переключился {nchg} раз (с учётом перехода в Z)")
                expect(f"{prog}: генератор = Z: светодиод повторяет уровень модели наводки ({n} проб, расхождений {bad}), "
                       f"бывают оба состояния", bad == 0 and states == {0, 1})
                seg_res.append(nchg)
        res["led"][prog] = dict(
            steps=[(t, names_lvl[v]) for t, v in steps],
            pin=[(us(t), v) for t, v in pin_trace(m, "A", 0, ga, 0, 60 * MS)],
            led=[(us(t), v) for t, v in lt],
            cfg=dict(crl=ga.crl, odr0=ga.odr & 1), z_changes=seg_res)

    # ========== 2. bin2dec: 16 комбинаций S4..S1 -> «00»…«15»
    def bin_run(prog, ndig, active_low, label):
        STEP = 30
        pins = {s: ("B", 8 + s) for s in range(4)}
        src = {pins[s]: [] for s in range(4)}
        for v in range(16):
            for s in range(4):
                bit = v >> s & 1
                src[pins[s]].append((v * STEP, (1 - bit) if active_low else bit))
        # Z-опыты: все Z; только S1 в Z (остальные «0» активного уровня «неактивны»)
        zt = 16 * STEP
        for s in range(4):
            src[pins[s]].append((zt, "Z"))
        src[pins[0]].append((zt + STEP, "Z"))
        for s in (1, 2, 3):
            src[pins[s]].append((zt + STEP, 1 if active_low else 0))
        r = run_elf(prog, src, (zt + 2 * STEP))
        m = r["m"]
        rows = []
        for v in range(16):
            t0 = (v * STEP + 10) * MS
            s_, d = shown(m, t0, t0 + 16 * MS, ndig)
            rows.append((v, s_, d))
        zs = []
        for k in range(2):
            t0 = (zt + k * STEP + 10) * MS
            zs.append(shown(m, t0, t0 + 16 * MS, ndig))
        return r, rows, zs

    for prog, active_low in (("bin2dec", False), ("bin2dec_activelow", True)):
        out.append(f"=== {prog}.c: {'активна «1» (генератор)' if not active_low else 'активен «0» (кнопки на GND, ACTIVE_LOW = 1)'} ===")
        r, rows, zs = bin_run(prog, 2, active_low, prog)
        m, ga, gb, gc = r["m"], r["ga"], r["gb"], r["gc"]
        out.append(f"  GPIOA.CRL = 0x{ga.crl:08X}, GPIOB.CRH = 0x{gb.crh:08X}, GPIOB.ODR[11:8] = 0x{gb.odr >> 8 & 0xF:X}, GPIOC.CRL = 0x{gc.crl:08X}")
        expect(f"{prog}: порты A, B, C тактируются", r["rcc"].enabled(2) and r["rcc"].enabled(3) and r["rcc"].enabled(4))
        expect(f"{prog}: GPIOA.CRL = 0x22222222 (PA0–PA7 — выходы push-pull)", ga.crl == 0x22222222)
        expect(f"{prog}: GPIOB.CRH[15:0] = 0x8888 (PB8–PB11 — входы с подтяжкой, CNF = 10) и ODR8–ODR11 = 1 (подтяжка вверх)",
               gb.crh & 0xFFFF == 0x8888 and gb.odr >> 8 & 0xF == 0xF)
        expect(f"{prog}: GPIOC.CRL[7:0] = 0x22 (PC0, PC1 — выходы push-pull)", gc.crl & 0xFF == 0x22)
        if not active_low:
            expect(f"{prog}: таблица digit_code в памяти = 3F 06 5B 4F 66 6D 7D 07 7F 6F", list(r["table"]) == CODES)
        wrong = [(v, s_) for v, s_, _ in rows if s_ != f"{v:02d}"]
        out.append("  S4S3S2S1 -> показание: " + ", ".join(f"{v:04b}->{s_}" for v, s_, _ in rows))
        expect(f"{prog}: все 16 комбинаций S4..S1 = 0000…1111 дают на индикаторе «00»…«15» (расхождений: {len(wrong)})", not wrong)
        expect(f"{prog}: код 1100 (S4 = S3 = 1) -> «12»: десятки «1» на PC0 (слева), единицы «2» на PC1 (справа)", rows[12][1] == "12")
        exp_all_z = "00" if active_low else "15"
        expect(f"{prog}: все четыре генератора в Z, подтяжка вверх: входы читаются «1» -> показание «{exp_all_z}»", zs[0][0] == exp_all_z)
        if not active_low:
            expect(f"{prog}: S1 = Z, S2 = S3 = S4 = 0: Z читается как «1» (подтяжка), показание «01»", zs[1][0] == "01")
        holds, cyc, overlap = hold_stats(m, 15 * MS, 400 * MS)
        hs = [h / MS for h in holds]
        cs = [c / MS for c in cyc]
        out.append(f"  удержание разряда {min(hs):.4f}…{max(hs):.4f} мс, период обновления {min(cs):.4f}…{max(cs):.4f} мс "
                   f"(частота {1000 / (sum(cs) / len(cs)):.1f} Гц), одновременно двух катодов: {overlap} тактов")
        expect(f"{prog}: удержание разряда 2,000 мс ± 0,02 мс (SysTick)", all(abs(h - 2.0) < 0.02 for h in hs))
        expect(f"{prog}: период обновления 4,000 мс ± 0,02 мс, частота мультиплексирования 250 Гц", all(abs(c - 4.0) < 0.02 for c in cs))
        expect(f"{prog}: перекрытия разрядов нет (никогда не включены оба катода)", overlap == 0)
        if prog == "bin2dec":
            # диаграмма мультиплексирования для кода 1111 («15») — окно в два периода
            tl = timeline(m, (15 * 30 + 10) * MS, (15 * 30 + 10) * MS + 8 * MS)
            res["mux"] = [(us(a - tl[0][0]), us(b - tl[0][0]), c, s) for a, b, c, s in tl]
            res["bin2dec"] = dict(
                rows=[dict(v=v, shown=s_) for v, s_, _ in rows],
                frames={str(v): rows[v][2] for v in (0, 5, 9, 10, 12, 15)},
                z_all=dict(shown=zs[0][0], duty=zs[0][1]), z_s1=dict(shown=zs[1][0]),
                hold_ms=sum(hs) / len(hs), cycle_ms=sum(cs) / len(cs))
        else:
            res["bin2dec_low"] = dict(shown=[s_ for _, s_, _ in rows], z_all=zs[0][0])

    # ========== 3. bin4: четыре разряда показывают S4..S1
    out.append("=== bin4.c: четыре разряда показывают биты S4 S3 S2 S1 ===")
    r, rows, zs = bin_run("bin4", 4, False, "bin4")
    m, ga, gc = r["m"], r["ga"], r["gc"]
    expect("bin4: GPIOC.CRL[15:0] = 0x2222 (PC0–PC3 — выходы push-pull), GPIOA.CRL = 0x22222222", gc.crl & 0xFFFF == 0x2222 and ga.crl == 0x22222222)
    out.append("  S4S3S2S1 -> показание: " + ", ".join(f"{v:04b}->{s_}" for v, s_, _ in rows))
    wrong = [(v, s_) for v, s_, _ in rows if s_ != f"{v:04b}"]
    expect(f"bin4: все 16 комбинаций показываются как двоичное число «0000»…«1111», S4 слева (расхождений: {len(wrong)})", not wrong)
    expect("bin4: комбинация S4..S1 = 0101 показана «0101»", rows[5][1] == "0101")
    holds, cyc, overlap = hold_stats(m, 15 * MS, 400 * MS)
    hs, cs = [h / MS for h in holds], [c / MS for c in cyc]
    out.append(f"  удержание разряда {min(hs):.4f}…{max(hs):.4f} мс, период {min(cs):.4f}…{max(cs):.4f} мс (частота {1000 / (sum(cs) / len(cs)):.1f} Гц)")
    expect("bin4: удержание разряда 2,000 мс ± 0,02 мс, период 8,000 мс ± 0,02 мс (125 Гц), перекрытий нет",
           all(abs(h - 2.0) < 0.02 for h in hs) and all(abs(c - 8.0) < 0.02 for c in cs) and overlap == 0)
    res["bin4"] = dict(rows=[dict(v=v, shown=s_) for v, s_, _ in rows],
                       frames={str(v): rows[v][2] for v in (1, 5, 10, 15)}, hold_ms=sum(hs) / len(hs), cycle_ms=sum(cs) / len(cs))

    # ========== 4. toggle: дребезг и фильтр
    def press_schedule(n_press, glitch_ms):
        rng = random.Random(BOUNCE_SEED)
        sched, presses = [(0, 0)], []
        for k in range(n_press):
            T = 50 + 150 * k
            b1 = bounce(rng, T, 0, 1)
            b2 = bounce(rng, T + 80, 1, 0)
            sched += b1 + b2
            presses.append(dict(t=T, last_flip=b1[-1][0], release=T + 80, flips=len(b1), flips_rel=len(b2)))
        if glitch_ms:
            sched += [(glitch_ms, 1), (glitch_ms + 3.0, 0)]
        return sched, presses

    out.append("=== toggle.c: переключатель-инвертор по S1 (PB8), дребезг и подавление ===")
    sched, presses = press_schedule(5, 900)
    r = run_elf("toggle", {("B", 8): sched}, 1000)
    m, ga, gb = r["m"], r["ga"], r["gb"]
    lt = led_trace(m)
    tg = lt[1:]
    expect("toggle: PB8 — вход с подтяжкой (CRH[3:0] = 0x8, ODR8 = 1), PA1 — выход (CRL[7:4] = 0x2)",
           gb.crh & 0xF == 0x8 and gb.odr >> 8 & 1 == 1 and ga.crl >> 4 & 0xF == 0x2)
    out.append("  S1: " + "; ".join(f"нажатие {p['t']} мс (переключений контакта {p['flips']}), отпускание {p['release']} мс ({p['flips_rel']})" for p in presses))
    out.append("  переключения светодиода, мс: " + ", ".join(f"{us(t) / 1000:.2f}" for t, _ in tg))
    expect(f"toggle: на 5 нажатий с дребезгом 5 мс светодиод переключился ровно 5 раз (было {len(tg)}), состояния чередуются 1, 0, 1, 0, 1",
           len(tg) == 5 and [v for _, v in tg] == [1, 0, 1, 0, 1])
    dl = [(t / MS - p["t"]) for (t, _), p in zip(tg, presses)]
    out.append("  задержка от начала нажатия до переключения светодиода: " + ", ".join(f"{x:.2f}" for x in dl) + " мс")
    expect("toggle: переключение происходит через 9–17 мс после начала нажатия (дребезг до 5 мс + фильтр 10 опросов по 1 мс)",
           len(dl) == 5 and all(9.0 <= x <= 17.0 for x in dl))
    expect("toggle: отпускание (с дребезгом) светодиод не переключает; короткая помеха 3 мс на 900 мс игнорируется",
           not any(p["release"] <= t / MS < p["release"] + 30 for t, _ in tg for p in presses) and not any(t / MS > 890 for t, _ in tg))
    # старт с S1 = 1: ложного переключения нет
    r0 = run_elf("toggle", {("B", 8): [(0, 1)]}, 60)
    expect("toggle: если S1 уже в положении «1» при включении, светодиод не переключается (начальное состояние считывается)",
           len(led_trace(r0["m"])) == 1)
    # без фильтра (toggle_naive.c)
    sched3, presses3 = press_schedule(3, 480)
    rn = run_elf("toggle_naive", {("B", 8): sched3}, 560)
    ln = led_trace(rn["m"])[1:]
    out.append(f"  toggle_naive (без фильтра): на 3 нажатия и одну помеху светодиод переключился {len(ln)} раз: "
               + ", ".join(f"{us(t) / 1000:.3f}" for t, _ in ln) + " мс")
    expect(f"toggle_naive: без фильтра на 3 нажатия светодиод переключается {len(ln)} раз (а не 3): результат зависит от дребезга", len(ln) > 3)
    sched3f, _ = press_schedule(3, 480)
    rf = run_elf("toggle", {("B", 8): sched3f}, 560)
    lf = led_trace(rf["m"])[1:]
    expect(f"toggle: на том же сценарии (3 нажатия + помеха 3 мс) переключений ровно 3 (было {len(lf)})", len(lf) == 3)
    p0 = presses[0]
    res["bounce"] = dict(
        t0=p0["t"], flips=[(us(round(t * MS)), v) for t, v in sched if p0["t"] <= t <= p0["t"] + 5.0],
        naive=[(us(t), v) for t, v in led_trace(rn["m"])], filt=[(us(t), v) for t, v in lt],
        naive_count=len(ln), filt_count=len(tg), press=presses, press3=presses3,
        sched3=sched3, filt3=[(us(t), v) for t, v in led_trace(rf["m"])], glitch=900)

    # ========== 5. modes: режимы светодиода по S2S1
    out.append("=== modes.c: режимы мигания по S2 S1 ===")
    plan = [(0, 0b00), (200, 0b01), (2400, 0b10), (3400, 0b11), (3800, 0b00)]
    src = {("B", 8): [(t, md & 1) for t, md in plan], ("B", 9): [(t, md >> 1) for t, md in plan]}
    r = run_elf("modes", src, 4200)
    m, gb = r["m"], r["gb"]
    lt = led_trace(m)
    expect("modes: PB8, PB9 — входы с подтяжкой (CRH[7:0] = 0x88, ODR8, ODR9 = 1)", gb.crh & 0xFF == 0x88 and gb.odr >> 8 & 3 == 3)
    res["modes"] = dict(plan=plan, led=[(us(t), v) for t, v in lt])
    for (t0, md), (t1, _) in zip(plan, plan[1:] + [(4200, 0)]):
        ch = [(t, v) for t, v in lt[1:] if t0 * MS <= t < t1 * MS]
        name = {0: "00 — выключен", 1: "01 — мигание медленно", 2: "10 — мигание быстро", 3: "11 — включён постоянно"}[md]
        if md in (0, 3):
            want = 0 if md == 0 else 1
            states = {led_at(lt, t) for t in range(int((t0 + 5) * MS), int((t1 - 1) * MS), 20000)}
            n_in = len(ch)
            out.append(f"  S2S1 = {name}: {t0}–{t1} мс, переключений светодиода в режиме: {n_in}")
            expect(f"modes: S2S1 = {name}: светодиод {'погашен' if md == 0 else 'горит'} весь отрезок ({t0 + 5}–{t1} мс)", states == {want})
        else:
            half = 500 if md == 1 else 100
            times = [t for t, _ in ch]
            iv = [(b - a) / MS for a, b in zip(times, times[1:])]
            first_ch = (ch[0][0] / MS - t0) if ch else None
            out.append(f"  S2S1 = {name}: {t0}–{t1} мс; интервалы между переключениями {min(iv):.3f}…{max(iv):.3f} мс; "
                       f"первое переключение через {first_ch:.3f} мс после смены S2S1; переключений {len(ch)}")
            expect(f"modes: S2S1 = {name}: полупериод {half} мс ± 1,1 мс (период {2 * half} мс, {1000 / (2 * half):g} Гц), чередование горит/погашен",
                   all(abs(x - half) < 1.1 for x in iv) and all(ch[i][1] != ch[i + 1][1] for i in range(len(ch) - 1)))
            if md == 1:
                res["modes"]["slow_iv"] = (min(iv), max(iv))
            else:
                res["modes"]["fast_iv"] = (min(iv), max(iv))

    # ========== 6. counter: счётчик нажатий 0–9
    out.append("=== counter.c: счётчик нажатий S1 на индикаторе, 0–9 ===")
    sched, presses = press_schedule(12, 0)
    r = run_elf("counter", {("B", 8): sched}, 50 + 150 * 12 + 50)
    m, gb, gc = r["m"], r["gb"], r["gc"]
    expect("counter: GPIOC.CRL[7:0] = 0x22, GPIOA.CRL = 0x22222222, PB8 — вход с подтяжкой", gc.crl & 0xFF == 0x22 and r["ga"].crl == 0x22222222 and gb.crh & 0xF == 0x8)
    s0, d0 = shown(m, 20 * MS, 40 * MS, 2)
    seq, frames = [s0], {"0": d0}
    for k, p in enumerate(presses):
        t = (p["t"] + 60) * MS
        s_, d = shown(m, t, t + 10 * MS, 2)
        seq.append(s_)
        frames.setdefault(s_.strip(), d)
        if k == 9:
            frames["wrap"] = d                # показание после 10-го нажатия (сброс 9 -> 0)
    out.append("  показания до нажатий и после каждого из 12 нажатий: " + " ".join(f"«{x.strip()}»" for x in seq))
    expect("counter: до первого нажатия «0»; после нажатий 1…12: 1 2 3 4 5 6 7 8 9 0 1 2 (после 9 — сброс в 0)",
           [x.strip() for x in seq] == [str(i % 10) for i in range(13)])
    expect("counter: левый разряд (PC0) погашен, цифра — только в правом разряде (PC1)", all(x[0] == " " for x in seq))
    # число изменений кода на сегментах: 1 начальное + 12 нажатий (отпускание и дребезг не считают)
    codes = [e[3] & 0x7F for e in changes(m, "A") if e[2] in ("ODR",)]
    expect(f"counter: запись нового кода на сегменты — по одной на нажатие ({len(codes) - 1} + начальная) при дребезге контакта", len(codes) == 13)
    res["counter"] = dict(seq=[x.strip() for x in seq], frames={k: frames[k] for k in ("0", "1", "9", "wrap")})

    out.append("ИТОГ: " + ("все проверки пройдены" if ok else "ЕСТЬ ОШИБКИ"))
    text = "\n".join(out)
    print(text)
    with open(os.path.join(SIM, "run.log"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    with open(os.path.join(SIM, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
