"""Built-in self-check: a handful of falsifiable facts shown in the README.

``python -m floatlens selftest`` runs these checks and exits non-zero if any
of them fails.  The full suite lives in ``tests/``.
"""
from __future__ import annotations

from .bits import bits_of, float_of, hex_float
from .decimal_parse import parse_bits
from .dragon4 import format_bits
from .exact import exact_decimal
from .exactsum import exact_sum
from .ulp import next_float, ulp_distance


def run_selftest() -> tuple[bool, list[str]]:
    lines: list[str] = []
    ok = True

    def check(name: str, got, want) -> None:
        nonlocal ok
        good = got == want
        ok = ok and good
        lines.append(f"{'PASS' if good else 'FAIL'}  {name}: got {got!r}, want {want!r}")

    check("parse 0.1 bits", f"0x{parse_bits('0.1'):016x}", "0x3fb999999999999a")
    check("format 0.1", format_bits(parse_bits("0.1")), "0.1")
    check("exact 0.1", exact_decimal(0.1), "0.1000000000000000055511151231257827021181583404541015625")
    check("0.1+0.2 rounded", exact_sum([0.1, 0.2]).rounded, 0.30000000000000004)
    check(
        "0.1+0.2 exact",
        exact_sum([0.1, 0.2]).exact,
        "0.3000000000000000166533453693773481063544750213623046875",
    )
    check("parse 9007199254740993 (tie to even)", f"0x{parse_bits('9007199254740993'):016x}", "0x4340000000000000")
    check("parse 9007199254740995 (tie to even)", f"0x{parse_bits('9007199254740995'):016x}", "0x4340000000000002")
    check("underflow tie 2^-1075 -> +0.0", format_bits(parse_bits("2.470328229206232720882843964341106861825e-324")), "0.0")
    check("just above 2^-1075 -> 5e-324", format_bits(parse_bits("2.470328229206232720882843964341106861826e-324")), "5e-324")
    check("overflow tie 2^1024-2^970 -> inf", format_bits(parse_bits("1.79769313486231580793728971405303415079934132710037826936174e308")), "inf")
    check("one below overflow tie -> max", format_bits(parse_bits("1.79769313486231580793728971405303415079934132710037826936173e308")), "1.7976931348623157e+308")
    check("1e23 shortest", format_bits(parse_bits("9.999999999999999e22")), "1e+23")
    check("min subnormal hex", hex_float(0x0000000000000001), "0x0.0000000000001p-1022")
    check("next(1.0)", format_bits(bits_of(next_float(1.0))), "1.0000000000000002")
    check("ulp_distance(1.0, 1.0000000000000002)", ulp_distance(1.0, 1.0000000000000002), 1)
    check("round-trip 0.1 bits", bits_of(float_of(parse_bits("0.1"))), parse_bits("0.1"))
    return ok, lines
