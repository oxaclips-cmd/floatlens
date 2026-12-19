"""Decimal text <-> integer conversion that ignores the interpreter's digit limit.

CPython 3.11+ refuses to convert integers of more than
``sys.get_int_max_str_digits()`` decimal digits to or from strings.  The
default is 4300, but ``PYTHONINTMAXSTRDIGITS=640`` or ``-X int_max_str_digits``
can lower it to as little as 640.  floatlens legitimately handles more digits
than that: up to 801 significant decimal digits on input (see
``decimal_parse.MAX_SIGNIFICANT_DIGITS``) and exact expansions of up to ~1400
digits on output.  Those conversions are therefore done here, nine digits at a
time; every chunk is far below any limit CPython accepts, and the results are
the same whatever the interpreter limit is.
"""
from __future__ import annotations

_CHUNK = 9
_BASE = 10 ** _CHUNK


def decimal_to_int(text: str) -> int:
    """Convert a non-empty string of ASCII decimal digits to an ``int``."""
    n = len(text)
    first = n % _CHUNK or _CHUNK
    value = int(text[:first])
    for i in range(first, n, _CHUNK):
        value = value * _BASE + int(text[i : i + _CHUNK])
    return value


def int_to_decimal(value: int) -> str:
    """Decimal spelling of an ``int`` (any sign)."""
    if value < 0:
        return "-" + int_to_decimal(-value)
    if value < _BASE:
        return str(value)
    chunks: list[int] = []
    while value >= _BASE:
        value, rest = divmod(value, _BASE)
        chunks.append(rest)
    return str(value) + "".join(f"{rest:0{_CHUNK}d}" for rest in reversed(chunks))
