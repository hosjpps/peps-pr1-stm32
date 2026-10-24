"""Прогон программ ПР4 в симуляторе uCsim (s51, пакет SDCC) на частоте 12 МГц.

Запуск: python3 run_all.py   (предварительно: sh ../firmware/build.sh)
s51 запускается с сетевой консолью (-Z); последовательный порт uart0 пишет передаваемые байты в файл (-S out=...).
Точки останова: на команду записи в SBUF (MOV SBUF,@R1) в цикле передачи и на SETB P1.0 (конец передачи).
При каждом останове читаются счётчик тактов (12 тактов кварца = 1 машинный цикл = 1 мкс), R1 и @R1 (передаваемый
байт). Вторая программа (ti_probe) шагом в 1 машинный цикл показывает момент установки флага TI после записи в SBUF.
Результаты: sim/tx_bytes.log, sim/ti_probe.log, sim/tx_out.bin, sim/results.json.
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
PORT = 47500
XX, N, FIRST = 0x50, 10, 0x31


class Sim:
    """Один сеанс s51: команда -> текст ответа; весь обмен копится в self.log."""

    def __init__(self, ihx, title, fosc="12M", serial_out=None):
        global PORT
        PORT += 1
        self.log = [f"# {title}", f"# s51 -t 8051 -X {fosc} -R 1 build/{ihx}  (команды вводятся в консоль uCsim)"]
        args = ["s51", "-q", "-t", "8051", "-X", fosc, "-R", "1", "-Z", str(PORT), "-p", PROMPT]
        if serial_out:
            args += ["-S", f"uart=0,out={serial_out}"]
            self.log.append("# последовательный порт: -S uart=0,out=sim/tx_out.bin (передаваемые байты пишутся в файл)")
        self.p = subprocess.Popen(args + [os.path.join(BUILD, ihx)],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                self.s = socket.create_connection(("127.0.0.1", PORT))
                break
            except OSError:
                time.sleep(0.1)
        self.s.settimeout(120)
        self._read()

    def _read(self):
        buf = b""
        while not buf.endswith(PROMPT.encode()):
            buf += self.s.recv(65536)
        buf = re.sub(rb"\xff[\xfb-\xfe].", b"", buf).replace(b"\x00", b"").decode("utf-8", "replace")
        return buf.replace("\r", "")

    def cmd(self, c):
        self.s.sendall((c + "\n").encode())
        out = self._read()
        lines = out.split("\n")
        if lines and lines[0].strip() == c.strip():
            lines = lines[1:]
        body = "\n".join(lines)
        body = re.sub(r"\d*" + re.escape(PROMPT) + r"$", "", body).rstrip("\n")
        self.log.append(f"s51> {c}")
        if body:
            self.log.append(body)
        return body

    def close(self, name):
        self.s.sendall(b"quit\n")
        self.s.close()
        time.sleep(0.2)
        self.p.terminate()
        self.p.wait()
        with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
            f.write("\n".join(self.log) + "\n")


def clks(state_out):
    return int(re.search(r"\((\d+) clks\)", state_out.split("Total time")[1]).group(1))


def sfr(sim, addr):
    out = sim.cmd(f"ds 0x{addr:02x} 0x{addr:02x}")
    return int(re.match(r"^0x[0-9a-f]{2} ([0-9a-f]{2})", out.strip()).group(1), 16)


def addresses(name):
    """Адреса команд по листингу SDCC и карте компоновки (адрес в .lst - смещение от начала модуля)."""
    lst = open(os.path.join(BUILD, name + ".lst"), encoding="utf-8").read()
    mp = open(os.path.join(BUILD, name + ".map"), encoding="utf-8").read()
    base = int(re.search(r"C:\s+([0-9A-F]{8})\s+_main", mp).group(1), 16) - \
        int(re.search(r"^\s+([0-9A-F]{6})\s+\d+ _main:", lst, re.M).group(1), 16)
    ins = re.findall(r"^\s+([0-9A-F]{6}) (?:[0-9A-F]{2} )+\s*\[(\d+)\]\s+\d+\s+\t(\w+)\t?(.*)$", lst, re.M)
    ins = [(base + int(a, 16), op, args.strip()) for a, _, op, args in ins]
    return {
        "sbuf": [a for a, o, ar in ins if o == "mov" and ar.startswith("_SBUF,")][0],
        "end": [a for a, o, ar in ins if o == "setb" and ar == "_P1_0"][0] if name == "serial_tx" else 0,
    }


def run_tx(ad):
    out_file = os.path.join(HERE, "tx_out.bin")
    if os.path.exists(out_file):
        os.remove(out_file)
    sim = Sim("serial_tx.ihx", "ПР4: передача 10 байт в режиме 0, моменты записи в SBUF по счётчику тактов uCsim",
              serial_out=out_file)
    sim.cmd(f"break 0x{ad['sbuf']:04x}")
    sim.cmd(f"break 0x{ad['end']:04x}")
    sim.cmd("di 0x50 0x59")
    writes = []
    while True:
        out = sim.cmd("run")
        pc = int(re.search(r"Stop at 0x([0-9a-f]+)", out).group(1), 16)
        t = clks(sim.cmd("state"))
        if pc == ad["end"]:
            break
        m = re.search(r"@R1 ([0-9a-f]{2})", out)
        r1 = int(re.search(r"\n\s+[0-9a-f]{2} ([0-9a-f]{2}) [0-9a-f]{2} [0-9a-f]{2} [0-9a-f]{2} [0-9a-f]{2} [0-9a-f]{2} [0-9a-f]{2}\n@R0", out).group(1), 16)
        writes.append({"t_us": t / 12, "r1": r1, "byte": int(m.group(1), 16)})
    t_end = t / 12
    iram = sim.cmd("di 0x50 0x59")
    sim.cmd("ds 0x98 0x99")
    sim.cmd("step 1")                    # выполнить SETB P1.0, затем читать порт
    p1 = sfr(sim, 0x90)
    sim.cmd("info registers")
    sim.close("tx_bytes.log")
    time.sleep(0.2)
    data = open(out_file, "rb").read()
    return writes, t_end, data, [int(x, 16) for ln in iram.splitlines() for x in re.findall(r"[0-9a-f]{2}", ln[5:29])][:N], p1


def run_probe(fosc):
    ad = addresses("ti_probe")
    sim = Sim("ti_probe.ihx", f"ПР4: момент установки TI после записи в SBUF (режим 0), кварц {fosc}", fosc=fosc)
    sim.cmd(f"break 0x{ad['sbuf']:04x}")
    out = sim.cmd("run")
    t0 = clks(sim.cmd("state"))
    steps = []
    for _ in range(14):
        sim.cmd("step 1")
        t = clks(sim.cmd("state"))
        steps.append({"cycles": (t - t0) // 12, "TI": (sfr(sim, 0x98) >> 1) & 1})
    sim.close(f"ti_probe_{fosc}.log")
    return steps


def run_trace(ad):
    """Трасса одного периода передачи (от записи в SBUF до следующей записи): адрес, команда, машинные циклы."""
    sim = Sim("serial_tx.ihx", "ПР4: трасса одного периода цикла передачи (от записи в SBUF до следующей записи)")
    sim.cmd(f"break 0x{ad['sbuf']:04x} 3")
    out = sim.cmd("run")
    sim.cmd("delete 1")
    line = lambda o: re.findall(r"^0x([0-9a-f]{4})\s+(?:F\s+)?(?:[0-9a-f]{2} ?)+\s+([A-Z].*?)\s*$", o, re.M)[-1]
    steps = [line(out)]
    times = [clks(sim.cmd("state"))]
    ti = []
    while True:
        o = sim.cmd("step 1")
        times.append(clks(sim.cmd("state")))
        steps.append(line(o))
        if int(steps[-1][0], 16) == ad["sbuf"]:
            break
    sim.close("tx_trace.log")
    return [{"addr": int(a, 16), "op": " ".join(m.split()), "cycles": (times[i + 1] - times[i]) // 12}
            for i, (a, m) in enumerate(steps[:-1])]


if __name__ == "__main__":
    ad = addresses("serial_tx")
    print({k: f"0x{v:04X}" for k, v in ad.items()})
    writes, t_end, data, iram, p1 = run_tx(ad)
    periods = [b["t_us"] - a["t_us"] for a, b in zip(writes, writes[1:])]
    probe12 = run_probe("12M")
    trace = run_trace(ad)
    res = {"addr": ad, "writes": writes, "periods_us": periods, "t_first_write_us": writes[0]["t_us"],
           "t_end_us": t_end, "uart_bytes": list(data), "iram_50": iram, "p1": p1,
           "probe_12M": probe12, "trace": trace}
    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("записи в SBUF:", [(w["r1"], hex(w["byte"])) for w in writes])
    print("периоды, мкс:", periods, "до конца:", t_end)
    print("uart:", data, "iram:", [hex(x) for x in iram], "P1: %02X" % p1)
    print("probe12", [(s["cycles"], s["TI"]) for s in probe12])
    print("trace", [(t["op"], t["cycles"]) for t in trace], sum(t["cycles"] for t in trace))
