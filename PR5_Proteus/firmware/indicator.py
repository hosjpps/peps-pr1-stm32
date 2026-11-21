"""Модель семисегментного индикатора с общим катодом (общая для эмуляторов и расчётов ПР5).

Бит кода порта -> сегмент определяется схемой подключения: wiring[бит] = индекс сегмента (0 = a ... 6 = g, 7 = dp).
Исправная схема - PA0..PA7 -> a..g, dp; диагностика варианта 5 - линии a и g поменяны местами (PA0 -> g, PA6 -> a).
"""
SEG_NAMES = "abcdefg"
CODES = [0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F]    # таблица 9.21, общий катод

NORMAL = {i: i for i in range(8)}
SWAP_AG = {**NORMAL, 0: 6, 6: 0}


def lit(code, wiring=NORMAL):
    """Множество включённых сегментов (индексы 0..7) при коде на линиях PA0..PA7."""
    return frozenset(wiring[b] for b in range(8) if code >> b & 1)


def name(segs):
    return "".join(SEG_NAMES[s] if s < 7 else "dp" for s in sorted(segs)) or "-"


def recognized(segs):
    """Цифра, которую читатель увидит на индикаторе, или None, если сегменты не образуют цифру."""
    for d, c in enumerate(CODES):
        if lit(c) == frozenset(segs):
            return d
    return None
