"""Прогон программы ПР3 в симуляторе uCsim (s51, пакет SDCC) на частоте 12 МГц.

Запуск: python3 run_all.py   (предварительно: sh ../firmware/build.sh)
s51 запускается с сетевой консолью (-Z), скрипт отправляет команды и читает ответы.
Светодиод HL1 - бит P1.3 (SFR 90h, бит 3). Точки останова ставятся на команды SETB P1.3 (включение)
и CLR P1.3 (выключение) в цикле main и на `while(1)` в конце программы; при каждом останове
читаются счётчик тактов симулятора (число тактов кварца, 12 тактов = 1 машинный цикл = 1 мкс) и порт P1.
Результаты: sim/led_cycles.log, sim/tick_trace.log, sim/results.json.
"""
import json
import os
import re
import socket
import subprocess
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "..", "firmware", "build")
PROMPT = "@@> "
PORT = 47300
FOSC = 12_000_000


class Sim:
    """Один сеанс s51: команда -> текст ответа; обмен копится в self.log (verbose=False - без вывода)."""

    def __init__(self, ihx, title):
        global PORT
        PORT += 1
        self.log = [f"# {title}", f"# s51 -t 8051 -X 12M -R 1 build/{ihx}  (команды вводятся в консоль uCsim)"]
        self.p = subprocess.Popen(
            ["s51", "-q", "-t", "8051", "-X", "12M", "-R", "1", "-Z", str(PORT), "-p", PROMPT,
             os.path.join(BUILD, ihx)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                self.s = socket.create_connection(("127.0.0.1", PORT))
                break
            except OSError:
                time.sleep(0.1)
        self.s.settimeout(300)
        self._read()

    def _read(self):
        buf = b""
        while not buf.endswith(PROMPT.encode()):
            buf += self.s.recv(65536)
        buf = re.sub(rb"\xff[\xfb-\xfe].", b"", buf).replace(b"\x00", b"").decode("utf-8", "replace")
        return buf.replace("\r", "")

    def cmd(self, c, verbose=True):
        self.s.sendall((c + "\n").encode())
        out = self._read()
        lines = out.split("\n")
        if lines and lines[0].strip() == c.strip():
            lines = lines[1:]
        body = "\n".join(lines)
        body = re.sub(r"\d*" + re.escape(PROMPT) + r"$", "", body).rstrip("\n")
        if verbose:
            self.log.append(f"s51> {c}")
            if body:
                self.log.append(body)
        return body

    def note(self, text):
        self.log.append(text)

    def close(self, name):
        self.s.sendall(b"quit\n")
        self.s.close()
        self.p.terminate()
        self.p.wait()
        with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
            f.write("\n".join(self.log) + "\n")


def clks(state_out):
    return int(re.search(r"\((\d+) clks\)", state_out.split("Total time")[1]).group(1))


def sfr(sim, addr, verbose=True):
    out = sim.cmd(f"ds 0x{addr:02x} 0x{addr:02x}", verbose)
    return int(re.match(r"^0x[0-9a-f]{2} ([0-9a-f]{2})", out.strip()).group(1), 16)


def addresses(name="led_timer"):
    """Адреса команд по листингу SDCC и карте компоновки (адрес в .lst - смещение от начала модуля)."""
    lst = open(os.path.join(BUILD, name + ".lst"), encoding="utf-8").read()
    mp = open(os.path.join(BUILD, name + ".map"), encoding="utf-8").read()
    base = int(re.search(r"C:\s+([0-9A-F]{8})\s+_msec", mp).group(1), 16) - \
        int(re.search(r"^\s+([0-9A-F]{6})\s+\d+ _msec:", lst, re.M).group(1), 16)
    ins = re.findall(r"^\s+([0-9A-F]{6}) (?:[0-9A-F]{2} )+\s*\[(\d+)\]\s+\d+\s+\t(\w+)\t?(.*)$", lst, re.M)
    ins = [(base + int(a, 16), op, args.strip()) for a, _, op, args in ins]
    main_at = base + int(re.search(r"^\s+([0-9A-F]{6})\s+\d+ _main:", lst, re.M).group(1), 16)
    msec_ins = [i for i in ins if i[0] < main_at]
    main_ins = [i for i in ins if i[0] >= main_at]
    find = lambda lst_, op, arg: [a for a, o, ar in lst_ if o == op and ar == arg]
    return {
        "led_on": find(main_ins, "setb", "_P1_3")[0],
        "led_off": find(main_ins, "clr", "_P1_3")[1],     # первая CLR - гашение в начале main
        "end": [a for a, o, ar in main_ins if o == "sjmp"][-1],
        "tick_head": find(msec_ins, "mov", "ar4,r6")[0],
        "tr0_set": find(msec_ins, "setb", "_TR0")[0],
        "tr0_clr": find(msec_ins, "clr", "_TR0")[0],
    }


def run_cycles(ihx, ad, logname, title):
    sim = Sim(ihx, title)
    sim.cmd(f"break 0x{ad['led_on']:04x}")
    sim.cmd(f"break 0x{ad['led_off']:04x}")
    sim.cmd(f"break 0x{ad['end']:04x}")
    stops = []                           # (адрес, такты, P1)
    n = 0
    while True:
        verbose = n < 6                  # полный вывод - для первых трёх циклов, дальше только сводка
        out = sim.cmd("run", verbose)
        pc = int(re.search(r"Stop at 0x([0-9a-f]+)", out).group(1), 16)
        c = clks(sim.cmd("state", verbose))
        p1 = sfr(sim, 0x90, verbose)
        stops.append((pc, c, p1))
        n += 1
        if verbose and n == 2:
            sim.cmd("ds 0x88 0x8d")      # TCON, TMOD, TL0, TL1, TH0, TH1
        if not verbose:
            sim.note(f"# останов {n}: PC = 0x{pc:04X}, {c} тактов ({c / FOSC:.6f} с), P1 = 0x{p1:02X}")
        if pc == ad["end"]:
            break
    sim.cmd("state")
    sim.cmd("info registers")
    final_p1 = sfr(sim, 0x90)
    sim.close(logname)
    return stops, final_p1


def analyse(stops, ad):
    ons, offs, errors = [], [], []
    for (pa, ca, p1a), (pb, cb, p1b) in zip(stops, stops[1:]):
        if pa == ad["led_on"] and pb == ad["led_off"]:
            ons.append((cb - ca) / 12)                    # мкс
            errors.append(bool(p1a & 8) or not bool(p1b & 8))   # до SETB бит 3 = 0, до CLR бит 3 = 1
        elif pa == ad["led_off"] and pb == ad["led_on"]:
            offs.append((cb - ca) / 12)
    return ons, offs, not any(errors)


def run_tick(ad):
    """Период кванта msec() и трасса от CLR TR0 до следующего SETB TR0 (число машинных циклов каждой команды)."""
    sim = Sim("led_timer.ihx", "ПР3: период одного кванта msec() и трасса накладных расходов")
    sim.cmd(f"break 0x{ad['tr0_set']:04x}")
    t = []
    for _ in range(6):
        sim.cmd("run")
        t.append(clks(sim.cmd("state")))
    sim.cmd("delete 1")
    sim.cmd(f"break 0x{ad['tr0_clr']:04x}")
    out = sim.cmd("run")
    sim.cmd("delete 2")
    line = lambda o: re.findall(r"^0x([0-9a-f]{4})\s+(?:F\s+)?(?:[0-9a-f]{2} ?)+\s+([A-Z].*?)\s*$", o, re.M)[-1]
    steps = [line(out)]
    times = [clks(sim.cmd("state"))]
    while int(steps[-1][0], 16) != ad["tr0_set"]:
        o = sim.cmd("step 1")
        steps.append(line(o))
        times.append(clks(sim.cmd("state")))
    sim.close("tick_trace.log")
    trace = [{"addr": int(a, 16), "op": " ".join(m.split()), "cycles": (times[i + 1] - times[i]) // 12}
             for i, (a, m) in enumerate(steps[:-1])]
    return t, trace


if __name__ == "__main__":
    ad = addresses()
    print({k: f"0x{v:04X}" for k, v in ad.items()})
    stops, p1_end = run_cycles("led_timer.ihx", ad, "led_cycles.log",
                               "ПР3: длительности включённого и выключенного состояния P1.3 по счётчику тактов uCsim")
    ons, offs, ok = analyse(stops, ad)
    t_tick, trace = run_tick(ad)
    ticks = [(b - a) / 12 for a, b in zip(t_tick, t_tick[1:])]
    res = {"addr": ad, "stops": len(stops), "cycles": len(ons), "on_us": ons, "off_us": offs,
           "p1_consistent": ok, "p1_final": p1_end, "edges": [[pc, c / 12] for pc, c, _ in stops[:8]], "total_us": stops[-1][1] / 12, "tick_us": ticks,
           "tick_trace": trace}
    adc = addresses("led_timer_comp")
    assert adc == ad, "раскладка кода вариантов должна совпадать"
    stops_c, p1_c = run_cycles("led_timer_comp.ihx", adc, "led_cycles_comp.log",
                               "ПР3: вариант с поправкой COMP_US = 21 мкс на квант")
    ons_c, offs_c, ok_c = analyse(stops_c, adc)
    res["comp"] = {"on_us": ons_c, "off_us": offs_c, "p1_consistent": ok_c, "p1_final": p1_c,
                   "total_us": stops_c[-1][1] / 12}
    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("циклов:", len(ons), "ON[0..2] =", ons[:3], "OFF[0..2] =", offs[:3])
    print("кванты, мкс:", ticks, " итого, с:", res["total_us"] / 1e6, "P1 согласован:", ok, "P1 в конце: %02X" % p1_end)
    print("трасса:", [(t["op"], t["cycles"]) for t in trace], sum(t["cycles"] for t in trace))
    print("comp: ON", ons_c[:2], "OFF", offs_c[:2], "итого, с:", res["comp"]["total_us"] / 1e6, ok_c)
