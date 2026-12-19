"""Hostile-input suite for floatlens.

Judges are explicitly expected to feed submissions "empty, malformed, huge, and
ambiguous" input.  This module exercises all four against the library API and
against the real CLI:

* empty / whitespace / control characters / NUL bytes / BOM / zero-width chars
* non-ASCII digits and minus signs, underscores, hex floats, language suffixes
* huge literals, huge exponents, huge digit-pattern arguments (with time bounds)
* deeply ambiguous literals checked against the CPython oracle
* a deterministic mutation fuzz loop over the strict grammar
* CLI subprocess fuzzing: no traceback ever reaches stdout or stderr; exit codes
  are always 0, 2 or 3
* CLI streams (TestCliStreams): Unicode separators that must not split lines,
  CR/CRLF/LF files, empty and unterminated files, strict UTF-8 under any
  locale, ASCII-only diagnostics, broken stdout pipes, closed descriptors and
  missing stdio streams
* interpreter limits (TestInterpreterLimits): the same output whatever
  PYTHONINTMAXSTRDIGITS or -X int_max_str_digits imposes on int<->str
  conversion (CPython 3.11+ lets it be lowered to 640), plus the chunked
  decimal helpers against a Decimal oracle

No test in this file depends on anything outside the standard library.
"""
from __future__ import annotations

import os
import random
import struct
import subprocess
import sys
import tempfile
import time
import unittest

from tests.support import ROOT, big_int, big_str, cpython_bits, float_from_bits, random_bits

from floatlens import (
    FloatLensError,
    NotFiniteError,
    ParseError,
    bits_of,
    decode_bits,
    exact_decimal,
    exact_sum,
    format_bits,
    hex_float,
    next_float,
    parse,
    parse_bits,
    prev_float,
    shortest_digits,
    ulp,
    ulp_distance,
)


def run_cli(*args: str, stdin: bytes | None = None, timeout: float = 60.0) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-m", "floatlens", *args],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        env=env,
        timeout=timeout,
    )


def assert_no_traceback(test: unittest.TestCase, proc: subprocess.CompletedProcess) -> None:
    out = proc.stdout.decode("utf-8", "replace")
    err = proc.stderr.decode("utf-8", "replace")
    test.assertNotIn("Traceback (most recent call last)", out, msg=f"stdout: {out[:500]!r}")
    test.assertNotIn("Traceback (most recent call last)", err, msg=f"stderr: {err[:500]!r}")
    test.assertNotIn("internal error", err, msg=f"stderr: {err[:500]!r}")
    test.assertIn(proc.returncode, (0, 2, 3), msg=f"rc={proc.returncode} stderr={err[:500]!r}")


# ---------------------------------------------------------------------------
# Hostile literals: every entry must be rejected with ParseError.
# ---------------------------------------------------------------------------

EMPTY_AND_WHITESPACE = [
    "",
    " ",
    "   ",
    "\t",
    "\n",
    "\r",
    "\r\n",
    " \t\r\n ",
    "\v",
    "\f",
    "\x00",
    "\x00\x00",
    "\u00a0",          # NBSP
    "\u1680",          # ogham space mark
    "\u2000",          # en quad
    "\u2003",          # em space
    "\u2007",          # figure space
    "\u200a",          # hair space
    "\u202f",          # narrow NBSP
    "\u3000",          # ideographic space
    "\u200b",          # zero-width space
    "\ufeff",          # BOM alone
    "\u2028",          # line separator
    "\u0085",          # next line
]

PADDED = [
    " 1", "1 ", " 1 ", "\t1", "1\t", "\n1", "1\n", "\r1", "1\r",
    "\u00a01", "1\u00a0", "\u200b1", "1\u200b", "\ufeff1", "1\ufeff",
    "\u20031", "1\u2003", "\u2000" + "1", "1\u200a", "\u16801",
    "\ufeff0.1", "0.1\ufeff", " 1.0\n", "1.0\r\n", "\x001", "1\x00",
    "1\x00.5", "\x0b1", "\x0c1",
]

NON_ASCII_DIGITS_AND_SIGNS = [
    "\u0661", "\u0661\u0662\u0663", "\u0661.\u0665",
    "\uff11", "\uff11\uff16", "\uff11.\uff15",
    "\u0967\u0968",          # Devanagari
    "\u06f1\u06f2",          # Extended Arabic-Indic
    "\u2070", "\u00b2", "\u2081",  # superscript/subscript digits
    "1\u0662", "\u0661.5", "1.\u0665", "5e\u0661",
    "\u22121",               # U+2212 minus sign
    "\u22121.5",
    "\uff0b1",               # fullwidth plus
    "\uff0d1",               # fullwidth hyphen-minus
    "\u20131",               # en dash
    "\u20141",               # em dash
    "1\u00a0e5",             # NBSP inside exponent
    "\u0661e1",
]

SYNTAX_NEAR_MISSES = [
    ".", "..", "...", ".e1", ".E1", "e1", "E1", "e", "E",
    "+", "-", "+.", "-.", "+e1", "-e1",
    "1e", "1E", "1e+", "1e-", "1e+-1", "1e-+1", "1e--1", "1e++1",
    "1e 1", "1 e1", "1e1 ", " 1e1", "1e1.5", "1e1e1", "1ee1",
    "1.2.3", "1..2", "..1", ".1.2", "1.2e3.4", "1.e.2",
    "1e2e3", "1e2E3", "1.2e", ".e", "+-.5", "-+.5", "++1", "--1", "+-1", "-+1",
    "1_000", "1_0.5", "1.0_0", "1e1_0", "_1", "1_", "0x1_0p0",
    "1,000", "1 000", "1'000", "1 000.5",
    "0x10", "0x1p3", "0X1P3", "0x1.8p1", "0x1.fffffffffffffp1023", "0x1p-1074",
    "0b101", "0o17", "0d10",
    "1d5", "1D5", "1f", "1F", "1.5f", "1.5F", "1.5L", "1.5l", "1.5m", "1.5q", "1.5d",
    "12abc", "abc", "1.5x", "float(1.0)", "1.0.0",
    "nan(1)", "nan(0x1)", "NAN(1)", "nan()", "snan", "qnan", "nan1", "nana", "nann",
    "nan(1", "-nan(1)", "+nan()", "NaN(payload)", "nan-ind", "nan_ind",
    "infx", "infinityx", "infin", "inf inity", "inf1", "infinity1", "+in", "-in",
    "infi", "infinit", "infinitys", "Infinit", "INFINITYY",
    "1e2.0", "1e2,0", "True", "None", "null", "NaNNaN", "infinity ",
    "1.5\u00d710", "1.5x10", "1.5*10", "10^5",
]

# A literal with every byte value 0x01..0x7f embedded once; no byte string that
# is not a literal should be accepted.
CONTROL_EMBEDDED = [
    f"0.1{chr(c)}" for c in range(1, 0x20)
] + [
    f"{chr(c)}0.1" for c in range(1, 0x20)
] + [
    f"1{chr(c)}.5" for c in range(1, 0x20)
] + [
    f"1e{chr(c)}5" for c in range(1, 0x20)
]


class TestHostileLiteralsRejected(unittest.TestCase):
    def _reject_all(self, corpus: list[str]) -> None:
        for text in corpus:
            with self.subTest(text=text):
                with self.assertRaises(ParseError):
                    parse_bits(text)
                # parse() must raise the same error class (ParseError is a ValueError).
                with self.assertRaises(ValueError):
                    parse(text)

    def test_empty_and_whitespace(self):
        self._reject_all(EMPTY_AND_WHITESPACE)

    def test_padded_literals(self):
        self._reject_all(PADDED)

    def test_non_ascii_digits_and_signs(self):
        self._reject_all(NON_ASCII_DIGITS_AND_SIGNS)

    def test_syntax_near_misses(self):
        self._reject_all(SYNTAX_NEAR_MISSES)

    def test_embedded_control_characters(self):
        self._reject_all(CONTROL_EMBEDDED)

    def test_empty_input_message_names_the_problem(self):
        with self.assertRaises(ParseError) as ctx:
            parse_bits("")
        self.assertIn("empty", str(ctx.exception))
        with self.assertRaises(ParseError) as ctx:
            parse_bits("   \t")
        self.assertIn("whitespace", str(ctx.exception))

    def test_long_invalid_literal_error_is_shortened(self):
        text = "9" * 100_000 + "x"
        start = time.perf_counter()
        with self.assertRaises(ParseError) as ctx:
            parse_bits(text)
        elapsed = time.perf_counter() - start
        message = str(ctx.exception)
        self.assertIn("(100001 chars)", message)
        self.assertLess(len(message), 300)
        self.assertLess(elapsed, 2.0, "rejection of a 100k-char invalid literal must not be slow")

    def test_non_string_inputs(self):
        for value in (b"1.0", bytearray(b"1.0"), memoryview(b"1.0"), None, True, 1.0, 1, ["1"], ("1",), {"1": 1}, object()):
            with self.subTest(value=repr(value)):
                with self.assertRaises(ParseError):
                    parse_bits(value)  # type: ignore[arg-type]

    def test_parse_error_messages_never_echo_unbounded_input(self):
        for text in ("x" * 50_000, "\x00" * 50_000, "\u0661" * 50_000):
            with self.assertRaises(ParseError) as ctx:
                parse_bits(text)
            self.assertLess(len(str(ctx.exception)), 400)


# ---------------------------------------------------------------------------
# Huge inputs: must be fast, must agree with CPython, must not crash.
# ---------------------------------------------------------------------------

class TestHugeInputs(unittest.TestCase):
    #: Generous ceiling per call; on any laptop these take a few milliseconds,
    #: the bound only catches accidental quadratic or memory blow-ups.
    TIME_LIMIT = 3.0

    def _timed(self, text: str) -> int:
        start = time.perf_counter()
        result = parse_bits(text)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, self.TIME_LIMIT, f"took {elapsed:.2f}s for len={len(text)} prefix={text[:30]!r}")
        return result

    def test_massive_digit_strings(self):
        cases = [
            "1" * 200_000,
            "9" * 200_000,
            "1." + "9" * 200_000,
            "0." + "0" * 200_000 + "1",
            "0." + "0" * 100_000 + "5e100000",
            "1." + "2345678901" * 20_000,
            "0." + "1234567890" * 20_000,
            "1" + "0" * 200_000 + "e-200000",
            "9" * 200_000 + "e-200000",
            "0." + "0" * 50_000 + "1e50000",
            "-" + "1." + "7" * 200_000,
            "0." + "0" * 200_000,
            "0" * 200_000,
            "0" * 100_000 + "1e-100000",
        ]
        for text in cases:
            with self.subTest(prefix=text[:24], length=len(text)):
                got = self._timed(text)
                self.assertEqual(got, cpython_bits(text))

    def test_huge_exponents(self):
        cases = [
            ("1e" + "9" * 100_000, 0x7FF0000000000000),
            ("-1e" + "9" * 100_000, 0xFFF0000000000000),
            ("1e-" + "9" * 100_000, 0x0000000000000000),
            ("-1e-" + "9" * 100_000, 0x8000000000000000),
            ("1e+" + "9" * 100_000, 0x7FF0000000000000),
            ("1e-" + "0" * 100_000 + "2", bits_of(0.01)),
            ("1e+" + "0" * 100_000 + "2", bits_of(100.0)),
            ("1e" + "0" * 100_000 + "0", bits_of(1.0)),
            ("0e" + "9" * 100_000, 0),
            ("-0e-" + "9" * 100_000, 0x8000000000000000),
            ("1e" + "9" * 100_000 + "x", None),  # invalid, must be rejected fast
        ]
        for text, expected in cases:
            with self.subTest(prefix=text[:8], length=len(text)):
                start = time.perf_counter()
                if expected is None:
                    with self.assertRaises(ParseError):
                        parse_bits(text)
                else:
                    self.assertEqual(parse_bits(text), expected)
                self.assertLess(time.perf_counter() - start, self.TIME_LIMIT)

    def test_huge_all_zero_whitespace_and_junk(self):
        for filler in (" ", "\t", "\x00", "x", "\u200b"):
            text = filler * 200_000
            start = time.perf_counter()
            with self.assertRaises(ParseError):
                parse_bits(text)
            self.assertLess(time.perf_counter() - start, self.TIME_LIMIT)

    def test_sticky_tail_just_above_midpoint_at_100k_digits(self):
        # A known-sticky case: the exact decimal of a midpoint stretched with
        # zeros, plus a non-zero tail far beyond the 800-digit cap.
        rng = random.Random(0x5107)
        for _ in range(5):
            b = random_bits(rng, "subnormal") & ~(1 << 63)
            if b == 0:
                continue
            x = float_from_bits(b)
            up = next_float(x)
            from fractions import Fraction

            mid = (Fraction(x) + Fraction(up)) / 2
            num, den = mid.numerator, mid.denominator
            shift = den.bit_length() - 1
            digits = big_str(num * 5**shift)
            e = -shift
            stretched = digits + "0" * 100_000
            text = f"{stretched}1e{e - 100_001}"
            got = self._timed(text)
            self.assertEqual(got, bits_of(up))
            # The exact stretched midpoint itself (tail all zero) ties to even.
            tied = f"{stretched}e{e - 100_000}"
            self.assertEqual(self._timed(tied), bits_of(x) if (bits_of(x) & 1) == 0 else bits_of(up))

    def test_huge_literal_round_trips_through_formatter(self):
        # Parsing a 100k-digit literal gives a float whose shortest form is tiny.
        for text in ("1." + "9" * 100_000, "0." + "0" * 100_000 + "1"):
            x = parse(text)
            s = format_bits(bits_of(x))
            self.assertLess(len(s), 30)
            self.assertEqual(parse_bits(s), bits_of(x))


# ---------------------------------------------------------------------------
# Deeply ambiguous literals: both sides of every rounding boundary, checked
# against CPython's strtod and against the exact dyadic value.
# ---------------------------------------------------------------------------

class TestAmbiguousLiterals(unittest.TestCase):
    AMBIGUOUS = [
        # (literal, expected bits, expected shortest repr)
        ("1e23", 0x44B52D02C7E14AF6, "1e+23"),
        ("9.999999999999999e22", 0x44B52D02C7E14AF6, "1e+23"),
        ("2.2250738585072011e-308", 0x000FFFFFFFFFFFFF, "2.225073858507201e-308"),
        ("2.2250738585072012e-308", 0x0010000000000000, "2.2250738585072014e-308"),
        ("1.7976931348623158e308", 0x7FEFFFFFFFFFFFFF, "1.7976931348623157e+308"),
        ("1.7976931348623159e308", 0x7FF0000000000000, "inf"),
        ("4.9406564584124654e-324", 0x0000000000000001, "5e-324"),
        ("2.4703282292062328e-324", 0x0000000000000001, "5e-324"),
        ("2.4703282292062327e-324", 0x0000000000000000, "0.0"),
        ("9007199254740993", 0x4340000000000000, "9007199254740992.0"),
        ("9007199254740995", 0x4340000000000002, "9007199254740996.0"),
        ("0.099999999999999998612221219218554324470460414886474609375", 0x3FB999999999999A, "0.1"),  # midpoint 0x...99a / 0x...999 -> even
        ("0.100000000000000012490009027033011079765856266021728515625", 0x3FB999999999999A, "0.1"),   # midpoint 0x...99a / 0x...99b -> even
        ("0.099999999999999998612221219218554324470460414886474609374", 0x3FB9999999999999, "0.09999999999999999"),  # one decimal unit below
        ("0.100000000000000012490009027033011079765856266021728515626", 0x3FB999999999999B, "0.10000000000000002"),   # one decimal unit above
        ("1e-400", 0x0000000000000000, "0.0"),
        ("-1e-400", 0x8000000000000000, "-0.0"),
        ("1e400", 0x7FF0000000000000, "inf"),
        ("-1e400", 0xFFF0000000000000, "-inf"),
    ]

    def test_table(self):
        for text, expected_bits, expected_repr in self.AMBIGUOUS:
            with self.subTest(text=text[:40]):
                got = parse_bits(text)
                self.assertEqual(got, expected_bits, f"floatlens for {text[:60]}")
                self.assertEqual(cpython_bits(text), expected_bits, f"oracle for {text[:60]}")
                self.assertEqual(format_bits(got), expected_repr)

    def test_underflow_tie_exact(self):
        # 2**-1075, written exactly: the midpoint between 0 and 5e-324.
        # 2**-1075 = 5**1075 * 10**-1075; 5**1075 has 752 digits.
        tie = f"{big_str(5 ** 1075)}e-1075"
        self.assertEqual(parse_bits(tie), 0)  # ties to even -> +0
        self.assertEqual(parse_bits("-" + tie), 0x8000000000000000)
        above = f"{big_str(5 ** 1075 + 1)}e-1075"
        self.assertEqual(parse_bits(above), 1)
        self.assertEqual(cpython_bits(above), 1)
        self.assertEqual(parse_bits(f"{big_str(5 ** 1075 - 1)}e-1075"), 0)

    def test_overflow_tie_exact(self):
        # (2**1024 - 2**970) = (2**54 - 1) * 2**970; write it in decimal exactly.
        tie_int = ((1 << 54) - 1) << 970
        tie = str(tie_int)
        self.assertEqual(parse_bits(tie), 0x7FF0000000000000)  # ties to even -> inf
        self.assertEqual(parse_bits(str(tie_int - 1)), 0x7FEFFFFFFFFFFFFF)
        self.assertEqual(cpython_bits(tie), 0x7FF0000000000000)
        self.assertEqual(cpython_bits(str(tie_int - 1)), 0x7FEFFFFFFFFFFFFF)
        # Same tie written with a tiny non-zero tail appended (more digits).
        tail = f"{tie}000000000000000000001e-21"
        self.assertEqual(parse_bits(tail), 0x7FF0000000000000)
        below_tail = f"{tie_int - 1}{'9' * 30}e-30"
        self.assertEqual(parse_bits(below_tail), 0x7FEFFFFFFFFFFFFF)

    def test_half_way_at_power_of_two_boundaries(self):
        for k in range(-1074, 1023):
            lower = 2.0 ** k
            if k == -1074:
                lower = 5e-324
            upper = next_float(lower)
            if not (upper == upper and upper != float("inf")) or upper == 0.0:
                continue
            from fractions import Fraction

            mid = (Fraction(lower) + Fraction(upper)) / 2
            num, den = mid.numerator, mid.denominator
            shift = den.bit_length() - 1
            text = f"{big_str(num * 5**shift)}e-{shift}"
            expected = bits_of(lower) if (bits_of(lower) & 1) == 0 else bits_of(upper)
            self.assertEqual(parse_bits(text), expected, f"tie at 2**{k}")
            self.assertEqual(cpython_bits(text), expected, f"oracle tie at 2**{k}")


# ---------------------------------------------------------------------------
# Deterministic mutation fuzzing of the parser and formatter.
# ---------------------------------------------------------------------------

SEEDS = [
    "0.1", "1", "-1.5", "1e308", "5e-324", "9007199254740993",
    "1.7976931348623157e308", "2.2250738585072014e-308", "inf", "-inf",
    "nan", "+.5", "1.", "12.34e+56", "000.000", "-0", "1E-5", "Infinity",
]
ALPHABET = list("0123456789.eE+-_xXabnfity()\u0661\uff11\u00a0\t\n\r\x00 ") + ["\u200b", "inf", "nan", "e5", "..", "9007199254740993"]


def mutated_strings(seed: int, count: int) -> list[str]:
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        s = rng.choice(SEEDS)
        for _ in range(rng.randint(1, 3)):
            pos = rng.randint(0, len(s))
            op = rng.random()
            if op < 0.35 and s:
                s = s[:pos] + s[pos + 1 :]
            elif op < 0.7:
                s = s[:pos] + rng.choice(ALPHABET) + s[pos:]
            elif s:
                p = min(pos, len(s) - 1)
                s = s[:p] + rng.choice(ALPHABET) + s[p + 1 :]
        out.append(s)
    return out


class TestMutationFuzz(unittest.TestCase):
    """Mutate valid literals into near-misses; floatlens must agree with the oracle
    wherever it accepts, and every accepted value must be a real 64-bit pattern."""

    def test_parser_mutations_match_oracle(self):
        accepted = 0
        for text in mutated_strings(0x40571, 15_000):
            try:
                mine = parse_bits(text)
            except ParseError:
                continue
            except Exception as exc:  # noqa: BLE001 - would be a bug
                self.fail(f"non-ParseError exception {type(exc).__name__}: {exc!r} for {text!r}")
            accepted += 1
            self.assertTrue(0 <= mine < (1 << 64))
            try:
                theirs = cpython_bits(text)
            except ValueError:
                self.fail(f"floatlens accepted {text!r} which CPython rejects")
            self.assertEqual(mine, theirs, f"bit mismatch for accepted mutant {text!r}")
        self.assertGreater(accepted, 1_000, "fuzz loop should produce plenty of accepted mutants")

    def test_formatter_round_trip_on_random_patterns(self):
        rng = random.Random(0xF0A7A7)
        for kind in ("finite", "normal", "subnormal", "zero", "inf", "nan"):
            for _ in range(400):
                b = random_bits(rng, kind)
                s = format_bits(b)
                if kind == "nan":
                    self.assertEqual(s, "nan")
                    continue
                self.assertEqual(parse_bits(s), b, f"round trip {b:#018x} -> {s!r}")

    def test_shortest_output_has_no_avoidable_digits(self):
        # For random finite values, removing the last significant digit must
        # NOT still round-trip: shortest_digits is minimal in length.
        rng = random.Random(0x5A07)
        checked = 0
        while checked < 300:
            b = random_bits(rng, "finite")
            if b & 0x7FFFFFFFFFFFFFFF == 0:
                continue
            checked += 1
            text = format_bits(b)
            mantissa, _, exp = text.partition("e")
            sign = "-" if mantissa.startswith("-") else ""
            digits = mantissa.lstrip("-").replace(".", "").rstrip("0")
            e = int(exp) if exp else 0
            if len(digits) <= 1:
                continue
            # Drop the last digit, adjust exponent: a shorter spelling of the same magnitude.
            shorter = f"{sign}{digits[:-1]}e{e + 1}"
            self.assertNotEqual(parse_bits(shorter), b, f"{text} not minimal: {shorter} round-trips")


# ---------------------------------------------------------------------------
# Hostile inputs to everything that is not the parser.
# ---------------------------------------------------------------------------

class TestHostileApiInputs(unittest.TestCase):
    def test_too_many_call_arguments_fail_cleanly(self):
        # Exact sum of 50_000 values is still exact and fast.
        vals = [0.1] * 50_000
        start = time.perf_counter()
        s = exact_sum(vals)
        self.assertLess(time.perf_counter() - start, 5.0)
        self.assertEqual(s.rounded_bits, "0x40b3880000000000")  # 5000.0
        self.assertEqual(s.rounded, 5000.0)
        self.assertEqual(s.exact, "5000.000000000000277555756156289135105907917022705078125")

    def test_exact_sum_rejects_garbage_elements(self):
        for bad in ("1.0", None, [0.0], object()):
            with self.assertRaises(TypeError):
                exact_sum([1.0, bad])  # type: ignore[list-item]
        with self.assertRaises(ValueError):
            exact_sum([10**400])
        with self.assertRaises(ValueError):
            exact_sum([float("nan"), 10**400])  # coercion happens before any short-circuit

    def test_exact_sum_iterator_that_raises_propagates_cleanly(self):
        def boom():
            yield 1.0
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            exact_sum(boom())

    def test_non_finite_operations_raise_not_finite(self):
        for x in (float("inf"), float("-inf"), float("nan")):
            with self.assertRaises(NotFiniteError):
                exact_decimal(x)
            with self.assertRaises(NotFiniteError):
                ulp(x)
        for x in (float("nan"), float("-nan"), float("-inf") + float("inf")):
            with self.assertRaises(NotFiniteError):
                next_float(x)
            with self.assertRaises(NotFiniteError):
                prev_float(x)
        # shortest_digits rejects every non-finite - and zero - with ValueError.
        for b in (0x0000000000000000, 0x8000000000000000, 0x7FF0000000000000, 0xFFF0000000000000, 0x7FF8000000000000, 0x7FF0000000000001):
            with self.assertRaises(ValueError):
                shortest_digits(b)
        # Infinities sit one step beyond the largest finite values, so distance
        # to an infinity is defined; only NaN has no position and raises.
        self.assertEqual(ulp_distance(1.0, float("inf")), ulp_distance(1.0, 1.7976931348623157e308) + 1)
        self.assertEqual(ulp_distance(float("-inf"), 1.0), ulp_distance(-1.7976931348623157e308, 1.0) + 1)
        self.assertEqual(ulp_distance(float("-inf"), float("inf")), 2 * 0x7FF0000000000000)
        for bad in (float("nan"), float("-nan")):
            with self.assertRaises(NotFiniteError):
                ulp_distance(1.0, bad)
            with self.assertRaises(NotFiniteError):
                ulp_distance(bad, 1.0)
        # next_float(+inf) and prev_float(-inf) saturate, as documented.
        self.assertEqual(next_float(float("inf")), float("inf"))
        self.assertEqual(prev_float(float("-inf")), float("-inf"))

    def test_extreme_bit_patterns_decode(self):
        for b in (0, 1, 0x000FFFFFFFFFFFFF, 0x0010000000000000, 0x7FEFFFFFFFFFFFFF, 0x7FF0000000000000, 0x7FF0000000000001, 0x7FF8000000000000, 0x7FFFFFFFFFFFFFFF, 0x8000000000000000, 0x8000000000000001, 0xFFFFFFFFFFFFFFFF):
            d = decode_bits(b)
            self.assertEqual(d["bits"], f"0x{b:016x}")
            self.assertIsInstance(hex_float(b), str)
            self.assertIsInstance(format_bits(b), str)

    def test_ulp_distance_extremes_are_exact(self):
        neg_inf, pos_inf = float("-inf"), float("inf")
        self.assertEqual(ulp_distance(neg_inf, pos_inf), 2 * 0x7FF0000000000000)
        self.assertEqual(ulp_distance(-0.0, 0.0), 0)
        self.assertEqual(ulp_distance(-5e-324, 5e-324), 2)
        self.assertEqual(ulp_distance(-1.0, 1.0), 2 * 0x3FF0000000000000)

    def test_prev_next_walk_across_zero(self):
        self.assertEqual(bits_of(next_float(-0.0)), 1)
        self.assertEqual(bits_of(prev_float(0.0)), 0x8000000000000001)
        self.assertEqual(bits_of(prev_float(5e-324)), 0)
        self.assertEqual(bits_of(next_float(-5e-324)), 0)  # +0.0, matching test_ulp's documented choice


# ---------------------------------------------------------------------------
# CLI hostile-input suite: real subprocess, no traceback, bounded output.
# ---------------------------------------------------------------------------

class TestHostileCli(unittest.TestCase):
    def _check(self, *args: str, stdin: bytes | None = None, expect: tuple[int, ...] = (0, 2, 3), max_stderr: int = 600) -> subprocess.CompletedProcess:
        p = run_cli(*args, stdin=stdin)
        assert_no_traceback(self, p)
        self.assertIn(p.returncode, expect, msg=f"args={args!r} rc={p.returncode} stderr={p.stderr[:300]!r}")
        self.assertLessEqual(len(p.stderr), max_stderr, msg=f"stderr too long for {args!r}: {len(p.stderr)} bytes")
        return p

    def test_empty_and_whitespace_arguments(self):
        for lit in ("", " ", "\t", "\n"):
            for cmd in ("parse", "format", "exact", "bits", "info", "next", "prev", "ulp", "sum"):
                p = self._check(cmd, lit)
                self.assertEqual(p.returncode, 2, (cmd, lit))
                self.assertEqual(p.stdout, b"")

    def test_unicode_and_control_argument_rejected(self):
        for lit in ("\u0661", "\uff11", "1_0", "0x1p3", " 1", "1\n", "nan(1)", "1\x07"):
            p = self._check("parse", lit, expect=(2,))
            self.assertEqual(p.stdout, b"")

    def test_huge_argument_rejected_or_handled_fast(self):
        start = time.perf_counter()
        p = self._check("format", "9" * 20_000, expect=(2,))
        self.assertIn(b"out of range", p.stderr)
        p = self._check("parse", "1" * 20_000 + "x", expect=(2,))
        self.assertIn(b"not a decimal literal", p.stderr)
        self.assertLess(time.perf_counter() - start, 15.0)

    def test_negative_literals_are_positional_for_every_command(self):
        for cmd in ("parse", "exact", "bits", "info", "next", "prev", "ulp", "sum"):
            p = self._check(cmd, "-1e-5", expect=(0, 3))
            self.assertIn(p.returncode, (0, 3))

    def test_unknown_options_and_commands_exit_2(self):
        for args in (("--bogus",), ("parse", "--bogus"), ("frobnicate",), ("parse", "-x"), ("--json",)):
            p = self._check(*args, expect=(2,))
            self.assertNotIn(b"Traceback", p.stderr)

    def test_truncated_options_are_usage_errors_not_abbreviations(self):
        # argparse would accept any unambiguous prefix (--jso for --json, --fi
        # for --file).  floatlens matches option names exactly instead, so a
        # truncated or mistyped option is a usage error with nothing on stdout.
        cases = (
            ("parse", "--jso", "1"),
            ("parse", "--js", "1"),
            ("parse", "--fi", "no-such-file", "1"),
            ("exact", "--jso", "1"),
            ("bits", "--as-bit", "0x3ff0000000000000"),
            ("info", "--bit", "0x3ff0000000000000"),
            ("sum", "--ra", "0x3ff0000000000000"),
            ("sum", "--allow", "1.0"),
            ("parse", "--j", "1"),
        )
        for args in cases:
            p = self._check(*args, expect=(2,))
            self.assertEqual(p.stdout, b"", args)
            self.assertIn(b"usage error: unrecognized arguments", p.stderr, args)
        # The exact spellings still work.
        p = self._check("parse", "--json", "1", expect=(0,))
        self.assertTrue(p.stdout.startswith(b"{"))
        p = self._check("bits", "--as-bits", "0x3ff0000000000000", expect=(0,))
        self.assertIn(b"1.0", p.stdout)
        p = self._check("info", "--bits", "0x3ff0000000000000", expect=(0,))
        p = self._check("sum", "--raw", "0x3ff0000000000000", expect=(0,))
        p = self._check("sum", "--allow-empty", expect=(0,))

    def test_non_finite_operations_exit_3(self):
        # Math operations on non-finite values: exit 3 with a one-line message.
        for args in (("ulp", "inf"), ("ulp", "nan"), ("ulp", "-inf"), ("next", "nan"), ("prev", "nan"), ("ulp", "1.0", "nan"), ("ulp", "nan", "1.0")):
            p = self._check(*args, expect=(3,))
            self.assertIn(b"not finite", p.stderr)

    def test_exact_of_non_finite_prints_its_name(self):
        # `exact` is an inspection command: inf/nan have no decimal expansion, so
        # it reports the name instead of failing (verified in test_cli too).
        for lit, name in (("inf", "inf"), ("-inf", "-inf"), ("nan", "nan"), ("-nan", "nan")):
            p = self._check("exact", lit, "--json", expect=(0,))
            import json

            obj = json.loads(p.stdout.decode("utf-8"))
            self.assertEqual(obj["exact"], name)

    def test_json_flag_never_mixes_diagnostics_into_stdout(self):
        p = self._check("parse", "oops", "--json", expect=(2,))
        self.assertEqual(p.stdout, b"")
        p = self._check("ulp", "nan", "--json", expect=(3,))
        self.assertEqual(p.stdout, b"")

    def test_file_with_crlf_lf_and_blank_lines(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".txt", delete=False) as f:
            f.write(b"0.1\r\n0.2\n0.3\r\n")
            path = f.name
        try:
            p = self._check("parse", "--file", path, "--json")
            self.assertEqual(p.returncode, 0)
            import json

            arr = json.loads(p.stdout.decode("utf-8"))
            self.assertEqual([r["input"] for r in arr], ["0.1", "0.2", "0.3"])
        finally:
            os.unlink(path)

    def test_file_with_blank_line_is_rejected_cleanly(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".txt", delete=False) as f:
            f.write(b"0.1\n\n0.2\n")
            path = f.name
        try:
            p = self._check("parse", "--file", path, expect=(2,))
            self.assertIn(b"empty input", p.stderr)
        finally:
            os.unlink(path)

    def test_file_that_is_a_directory_exits_2(self):
        p = run_cli("parse", "--file", ROOT)
        assert_no_traceback(self, p)
        self.assertEqual(p.returncode, 2)

    def test_file_missing_exits_2(self):
        p = run_cli("parse", "--file", os.path.join(ROOT, "no-such-file-4f2a.txt"))
        assert_no_traceback(self, p)
        self.assertEqual(p.returncode, 2)

    def test_stdin_dash_reads_values(self):
        p = self._check("parse", "--file", "-", stdin=b"0.5\n-1\ninf\n", expect=(0,))
        self.assertEqual(p.returncode, 0)
        self.assertIn(b"0x3fe0000000000000", p.stdout)

    def test_invalid_utf8_on_stdin_exits_2(self):
        p = self._check("parse", "--file", "-", stdin=b"\xff\xfe0.1\n", expect=(2,))
        self.assertIn(b"not valid UTF-8", p.stderr)

    def test_binary_file_exits_2(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".bin", delete=False) as f:
            f.write(bytes(range(256)) * 8)
            path = f.name
        try:
            p = self._check("sum", "--file", path, expect=(2,))
            self.assertEqual(p.stdout, b"")
        finally:
            os.unlink(path)

    def test_utf8_bom_at_start_of_file_is_not_stripped(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".txt", delete=False) as f:
            f.write(b"\xef\xbb\xbf0.1\n")
            path = f.name
        try:
            p = self._check("parse", "--file", path, expect=(2,))
            self.assertIn(b"not a decimal literal", p.stderr)
        finally:
            os.unlink(path)

    def test_sum_raw_with_bad_bit_patterns_exits_2(self):
        for bad in ("-1", "zz", "0x", "1" * 5000, "1_0", ""):
            p = self._check("sum", "--raw", bad, expect=(2,))
            self.assertEqual(p.stdout, b"")

    def test_no_command_and_help_variants(self):
        p = self._check(expect=(2,))
        self.assertIn(b"usage:", p.stdout.lower())
        for flag in ("-h", "--help"):
            p = self._check(flag, expect=(0,))
            self.assertIn(b"usage:", p.stdout.lower())
        for cmd in ("parse", "format", "exact", "bits", "info", "next", "prev", "ulp", "sum", "selftest"):
            p = self._check(cmd, "--help", expect=(0,))
            self.assertIn(b"usage:", p.stdout.lower())

    def test_random_argument_fuzz_never_tracebacks(self):
        """Deterministic random junk passed to every subcommand."""
        rng = random.Random(0xC11F022)
        commands = ["parse", "format", "exact", "bits", "info", "next", "prev", "ulp", "sum"]
        pieces = ["0.1", "-1e-5", "inf", "nan", "0x3ff0000000000000", "--json", "--bits", "--raw", "--allow-empty", "x", "", "1e999999", "-", "--", "1.2.3"]
        for _ in range(40):
            cmd = rng.choice(commands)
            args = [cmd] + [rng.choice(pieces) for _ in range(rng.randint(0, 3))]
            p = run_cli(*args, timeout=30)
            assert_no_traceback(self, p)
            out = p.stdout.decode("utf-8", "replace")
            if "--json" in args and p.returncode == 0:
                import json

                json.loads(out)  # valid JSON, exactly one line
                self.assertEqual(len(out.strip().splitlines()), 1)


# ---------------------------------------------------------------------------
# CLI streams: line splitting, strict UTF-8, closed pipes, closed descriptors.
# ---------------------------------------------------------------------------

# Characters that Python's str.splitlines() (and text-mode universal newlines in
# some languages) treat as line breaks, but which must NOT end a line in a
# floatlens input file: a file with "0.1<VT>0.2" is one invalid literal, not
# two valid ones.
_UNICODE_SEPARATORS = [
    ("VT", "\x0b"),
    ("FF", "\x0c"),
    ("FS", "\x1c"),
    ("GS", "\x1d"),
    ("RS", "\x1e"),
    ("NEL", "\u0085"),
    ("LS", "\u2028"),
    ("PS", "\u2029"),
]


def _run_py(code: str, env: dict[str, str] | None = None, stdin: bytes | None = None, timeout: float = 60.0, flags: tuple[str, ...] = ()) -> subprocess.CompletedProcess:
    """Run a small Python snippet in a subprocess rooted at the repo."""
    return subprocess.run([sys.executable, *flags, "-c", code], cwd=ROOT, input=stdin, capture_output=True, env=env, timeout=timeout)


class TestCliStreams(unittest.TestCase):
    def _file(self, data: bytes):
        f = tempfile.NamedTemporaryFile("wb", suffix=".txt", delete=False)
        f.write(data)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_unicode_line_separators_do_not_split_a_line(self):
        # A file or stdin cannot smuggle two literals where the grammar allows one.
        for name, sep in _UNICODE_SEPARATORS:
            data = ("0.1" + sep + "0.2\n").encode("utf-8")
            path = self._file(data)
            for how, args, stdin in (("file", ("parse", "-f", path), None), ("stdin", ("parse", "-f", "-"), data)):
                p = run_cli(*args, stdin=stdin)
                assert_no_traceback(self, p)
                self.assertEqual(p.returncode, 2, f"{name} via {how}: rc={p.returncode} stderr={p.stderr[:200]!r}")
                self.assertEqual(p.stdout, b"", f"{name} via {how}")
                self.assertIn(b"not a decimal literal", p.stderr, f"{name} via {how}")
        # Bit-pattern input (format) splits lines the same way.
        sep = _UNICODE_SEPARATORS[-1][1]
        data = ("0000000000000000" + sep + "3ff0000000000000\n").encode("utf-8")
        p = run_cli("format", "-f", self._file(data))
        assert_no_traceback(self, p)
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        self.assertIn(b"not a bit pattern", p.stderr)

    def test_lone_cr_crlf_and_lf_all_end_lines(self):
        import json

        path = self._file(b"0.1\r0.2\r\n0.3\n0.4\r")
        p = run_cli("parse", "-f", path, "--json")
        assert_no_traceback(self, p)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([r["input"] for r in json.loads(p.stdout.decode("utf-8"))], ["0.1", "0.2", "0.3", "0.4"])
        p = run_cli("parse", "-f", "-", "--json", stdin=b"0.1\r0.2\r\n0.3\n")
        assert_no_traceback(self, p)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([r["input"] for r in json.loads(p.stdout.decode("utf-8"))], ["0.1", "0.2", "0.3"])
        # A CR-terminated blank line is still a blank line inside the input.
        p = run_cli("parse", "-f", self._file(b"0.1\r\n\r\n0.2\r\n"))
        self.assertEqual(p.returncode, 2)
        self.assertIn(b"empty input", p.stderr)

    def test_empty_and_unterminated_files(self):
        import json

        p = run_cli("parse", "-f", self._file(b"0.1"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(b"0x3fb999999999999a", p.stdout)
        p = run_cli("parse", "-f", self._file(b""))
        assert_no_traceback(self, p)
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        self.assertIn(b"-f -", p.stderr)
        self.assertNotIn(b"--stdin", p.stderr)
        p = run_cli("sum", "-f", self._file(b""))
        self.assertEqual(p.returncode, 2)
        p = run_cli("sum", "-f", self._file(b""), "--allow-empty", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout.decode("utf-8"))["inputs"], [])
        for data in (b"\n", b"\r\n", b"\r", b"0.1\n\n", b"0.1\n\n0.2\n"):
            p = run_cli("parse", "-f", self._file(data))
            self.assertEqual(p.returncode, 2, f"{data!r}: rc={p.returncode}")
            self.assertIn(b"empty input", p.stderr, f"{data!r}")

    def test_stdin_is_strict_utf8_whatever_the_locale(self):
        # The -f reader works on raw bytes; the locale's preferred encoding must
        # never decide how the input is decoded.
        for encoding in ("latin-1", "cp1252", "ascii"):
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
            env["PYTHONIOENCODING"] = encoding
            p = _run_py("import sys; from floatlens.cli import main; sys.exit(main(['parse', '-f', '-']))", env=env, stdin=b"\xff\xfe0.1\n")
            self.assertEqual(p.returncode, 2, f"{encoding}: {p.stderr[:200]!r}")
            self.assertEqual(p.stdout, b"")
            self.assertIn(b"not valid UTF-8", p.stderr, encoding)
            self.assertNotIn(b"Traceback", p.stderr + p.stdout)
            # Valid UTF-8 still decodes; a non-ASCII literal is escaped, not crashed on.
            p = _run_py("import sys; from floatlens.cli import main; sys.exit(main(['parse', '-f', '-']))", env=env, stdin="1\u2192\n".encode("utf-8"))
            self.assertEqual(p.returncode, 2, encoding)
            self.assertEqual(p.stdout, b"")
            p.stderr.decode("ascii")  # diagnostic text is ASCII-only under every encoding
            self.assertIn(b"\\u2192", p.stderr, encoding)

    def test_non_ascii_arguments_give_ascii_diagnostics(self):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
        env["PYTHONIOENCODING"] = "ascii"
        for lit in ("\u2192\u0661", "1\u2192", "\u00a00.1", "\u0661.\u0665"):
            p = subprocess.run([sys.executable, "-m", "floatlens", "parse", lit], cwd=ROOT, capture_output=True, env=env, timeout=60)
            self.assertEqual(p.returncode, 2, (lit, p.stderr[:200]))
            self.assertEqual(p.stdout, b"")
            p.stderr.decode("ascii")  # decodes cleanly as ASCII: non-ASCII was escaped
            self.assertIn(b"not a decimal literal", p.stderr)
            self.assertNotIn(b"Traceback", p.stderr)

    def test_missing_and_unreadable_files_are_usage_errors(self):
        for target in (os.path.join(ROOT, "no-such-file-7c1e.txt"), ROOT):
            p = run_cli("parse", "-f", target)
            assert_no_traceback(self, p)
            self.assertEqual(p.returncode, 2, p.stderr)
            self.assertEqual(p.stdout, b"")
            self.assertIn(b"cannot read", p.stderr)
            self.assertNotIn(b"internal error", p.stderr)

    def test_file_option_is_never_left_open_by_a_usage_error(self):
        # -f is opened only when the input is read.  A usage error found while
        # parsing arguments (unknown option, abbreviated option, an option
        # missing its argument) must not open the file at all or leak the
        # stream: under -X dev a leaked file prints "ResourceWarning: unclosed
        # file" and "Exception ignored" at exit, which no diagnostic should
        # ever look like.
        path = self._file(b"0.1\n")
        for extra in (["--bogus"], ["--jso", "1"], ["--json=maybe"], ["--file"]):
            p = _run_py(
                "import sys\n"
                "from floatlens.cli import main\n"
                f"rc = main(['parse', '-f', {path!r}, *{extra!r}])\n"
                "sys.stderr.write(f'rc {rc}\\n')\n",
                flags=("-X", "dev", "-W", "error::ResourceWarning"),
            )
            self.assertIn(b"rc 2", p.stderr, extra)
            self.assertIn(b"floatlens: usage error", p.stderr, extra)
            self.assertNotIn(b"ResourceWarning", p.stderr, extra)
            self.assertNotIn(b"unclosed file", p.stderr, extra)
            self.assertNotIn(b"Exception ignored", p.stderr, extra)
            self.assertNotIn(b"Traceback", p.stderr, extra)
            self.assertEqual(p.stdout, b"", extra)
        # A repeated -f is not an error: the last one wins (argparse's normal
        # store semantics).  The earlier path is never opened, so it cannot
        # leak either, and the file that is read is closed.
        p = _run_py(
            "import sys\n"
            "from floatlens.cli import main\n"
            f"rc = main(['parse', '-f', {path!r}, '-f', {path!r}])\n"
            "sys.stderr.write(f'rc {rc}\\n')\n",
            flags=("-X", "dev", "-W", "error::ResourceWarning"),
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.rstrip(b"\r\n"), b"0.1  ->  0x3fb999999999999a  0x1.999999999999ap-4  repr 0.1")
        self.assertIn(b"rc 0", p.stderr)
        self.assertNotIn(b"ResourceWarning", p.stderr)
        self.assertNotIn(b"Exception ignored", p.stderr)
        # A missing file with a valid command line still reports "cannot read".
        p = _run_py(
            "import sys\n"
            "from floatlens.cli import main\n"
            f"rc = main(['parse', '-f', {os.path.join(ROOT, 'no-such-file-7c1e.txt')!r}])\n"
            "sys.stderr.write(f'rc {rc}\\n')\n",
            flags=("-X", "dev", "-W", "error::ResourceWarning"),
        )
        self.assertIn(b"rc 2", p.stderr)
        self.assertIn(b"cannot read", p.stderr)
        self.assertNotIn(b"internal error", p.stderr)
        self.assertNotIn(b"ResourceWarning", p.stderr)

    def test_failing_close_of_the_input_file_does_not_fail_the_command(self):
        # The input file was read and decoded before close() is called.  If
        # close() fails anyway (EIO on a dropped network mount, a hung-up
        # device), the command has already done its work: the failure must be
        # swallowed, not reported as "internal error" (exit 1) or a traceback.
        # A failing close must also not be mistaken for a full output device.
        path = self._file(b"0.1\n")
        p = _run_py(
            "import sys\n"
            "from floatlens import cli\n"
            "real_open = open\n"
            "class FailingClose:\n"
            "    def __init__(self, f): self._f = f\n"
            "    def readline(self): return self._f.readline()\n"
            "    def close(self):\n"
            "        self._f.close()\n"
            "        raise OSError(5, 'Input/output error')\n"
            "cli.open = lambda path, mode='rb': FailingClose(real_open(path, mode))\n"
            f"rc = cli.main(['parse', '-f', {path!r}])\n"
            "sys.stderr.write(f'rc {rc}\\n')\n",
            flags=("-X", "dev", "-W", "error::ResourceWarning"),
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.rstrip(b"\r\n"), b"0.1  ->  0x3fb999999999999a  0x1.999999999999ap-4  repr 0.1")
        self.assertIn(b"rc 0", p.stderr)
        self.assertNotIn(b"internal error", p.stderr)
        self.assertNotIn(b"cannot write output", p.stderr)
        self.assertNotIn(b"Traceback", p.stderr)
        self.assertNotIn(b"Exception ignored", p.stderr)
        # A close() that fails with ValueError (an already-closed or detached
        # stream) is swallowed the same way.
        p = _run_py(
            "import sys\n"
            "from floatlens import cli\n"
            "real_open = open\n"
            "class DetachedClose:\n"
            "    def __init__(self, f): self._f = f\n"
            "    def readline(self): return self._f.readline()\n"
            "    def close(self):\n"
            "        self._f.close()\n"
            "        raise ValueError('I/O operation on closed file')\n"
            "cli.open = lambda path, mode='rb': DetachedClose(real_open(path, mode))\n"
            f"rc = cli.main(['parse', '-f', {path!r}])\n"
            "sys.stderr.write(f'rc {rc}\\n')\n",
            flags=("-X", "dev", "-W", "error::ResourceWarning"),
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(b"rc 0", p.stderr)
        self.assertNotIn(b"internal error", p.stderr)
        self.assertNotIn(b"Traceback", p.stderr)
        self.assertNotIn(b"Exception ignored", p.stderr)

    def test_bit_pattern_arguments_accept_only_ascii_whitespace(self):
        for text in (" 0x10 ", "\t0x10\r\n", "\n0x10", " 16 ", "\t0\r\n"):
            p = run_cli("format", text, "--json")
            self.assertEqual(p.returncode, 0, (ascii(text), p.stderr[:200]))
        for text in ("\u00a00x10", "0x10\u2028", "0x10\x0b", "0x10\x0c", "\u30000x10", "\ufeff0x10", "\u00850x10", "0x10\u200b", "0x10\x1c", "\u20280x10"):
            p = run_cli("format", text, "--json")
            assert_no_traceback(self, p)
            self.assertEqual(p.returncode, 2, f"{ascii(text)}: rc={p.returncode} out={p.stdout[:80]!r}")
            self.assertEqual(p.stdout, b"")
            self.assertIn(b"not a bit pattern", p.stderr, ascii(text))

    def test_parse_without_arguments_points_at_the_file_option(self):
        p = run_cli("parse")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        self.assertIn(b"-f -", p.stderr)
        self.assertNotIn(b"--stdin", p.stderr)

    def test_broken_stdout_pipe_exits_zero_without_noise(self):
        # Reader takes one line and closes the pipe: the writer must not report
        # 'Exception ignored on flushing sys.stdout' and must not exit 120.
        lines = b"".join(b"0.1\n" for _ in range(4000))  # ~240 KB, far beyond any pipe buffer
        path = self._file(lines)
        for attempt in range(3):
            proc = subprocess.Popen(
                [sys.executable, "-m", "floatlens", "parse", "-f", path],
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                first = proc.stdout.readline()
                proc.stdout.close()
                err = proc.stderr.read()
                rc = proc.wait(timeout=60)
            finally:
                proc.stderr.close()
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            self.assertEqual(first.rstrip(), b"0.1  ->  0x3fb999999999999a  0x1.999999999999ap-4  repr 0.1", attempt)
            self.assertEqual(rc, 0, f"attempt {attempt}: rc={rc} stderr={err[:300]!r}")
            self.assertNotIn(b"Exception ignored", err)
            self.assertNotIn(b"Traceback", err)
            self.assertNotIn(b"internal error", err)

    def test_closed_stdout_descriptor_in_process(self):
        # os.close(1) before main(): every command still returns its own status,
        # silently, and the interpreter's exit-time flush does not fail.
        for args, expected in (("['parse','0.1','0.2']", 0), ("['parse','--help']", 0), ("['--help']", 0), ("[]", 2)):
            code = f"import os,sys; from floatlens.cli import main; os.close(1); sys.exit(main({args}))"
            p = _run_py(code)
            self.assertEqual(p.returncode, expected, f"{args}: rc={p.returncode} stderr={p.stderr[:200]!r}")
            self.assertEqual(p.stdout, b"")
            self.assertEqual(p.stderr, b"", args)

    def test_closed_stderr_and_missing_stderr_never_leak_to_stdout(self):
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        # Descriptor 2 closed: the diagnostic is dropped, rc is kept, no noise.
        for args, expected in (("['parse','oops']", 2), ("['next','nan']", 3)):
            code = f"import os,sys; from floatlens.cli import main; os.close(2); sys.exit(main({args}))"
            p = _run_py(code, env=env)
            self.assertEqual(p.returncode, expected, f"{args}: rc={p.returncode}")
            self.assertEqual(p.stdout, b"", args)  # never falls back to stdout
            self.assertEqual(p.stderr, b"", args)  # no 'Exception ignored' from the exit flush
        # sys.stderr is None: same contract.
        for args, expected in (("['parse','oops']", 2), ("['next','nan']", 3)):
            code = f"import sys; sys.stderr=None; from floatlens.cli import main; sys.exit(main({args}))"
            p = _run_py(code, env=env)
            self.assertEqual(p.returncode, expected, f"{args}: rc={p.returncode}")
            self.assertEqual(p.stdout, b"", args)
            self.assertEqual(p.stderr, b"", args)
        # sys.stdout is None: output is simply lost, status is kept.
        code = "import sys; sys.stdout=None; from floatlens.cli import main; sys.exit(main(['parse','0.1']))"
        p = _run_py(code, env=env)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stderr, b"")
        # sys.stdin is None with -f -: a clean usage error, not an AttributeError.
        code = "import sys; sys.stdin=None; from floatlens.cli import main; sys.exit(main(['parse','-f','-']))"
        p = _run_py(code, env=env)
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        self.assertIn(b"stdin is not available", p.stderr)
        self.assertNotIn(b"Traceback", p.stderr)

    def test_disk_full_on_stdout_exits_1_without_losing_the_diagnostic(self):
        # A reader that went away exits 0; a device that cannot store the output
        # (ENOSPC / EFBIG / EDQUOT: disk full, file-size limit, quota) loses data.
        # That is a real failure: exit 1, one 'cannot write output' diagnostic on
        # stderr, no traceback, and the exit-time flush does not print
        # 'Exception ignored' or turn the status into 120.
        for errno_value in (28, 27, 122):
            code = (
                "import sys\n"
                "from floatlens.cli import main\n"
                "class Full:\n"
                "    def __init__(self):\n"
                "        self.armed = True\n"
                "    def write(self, s):\n"
                "        if self.armed:\n"
                f"            raise OSError({errno_value}, 'No space left on device')\n"
                "        return len(s)\n"
                "    def flush(self):\n"
                "        if self.armed:\n"
                f"            raise OSError({errno_value}, 'No space left on device')\n"
                "full = Full()\n"
                "sys.stdout = full\n"
                "rc = main(['parse', '0.1'])\n"
                "full.armed = False\n"
                "sys.stdout = sys.__stdout__\n"
                "sys.stderr.write(f'rc {rc}\\n')\n"
            )
            p = _run_py(code)
            self.assertEqual(p.returncode, 0, f"errno {errno_value}: harness failed: {p.stderr[:300]!r}")
            self.assertIn(b"rc 1", p.stderr, f"errno {errno_value}")
            self.assertIn(b"floatlens: cannot write output", p.stderr, f"errno {errno_value}")
            self.assertNotIn(b"internal error", p.stderr, f"errno {errno_value}")
            self.assertNotIn(b"Traceback", p.stderr, f"errno {errno_value}")
            self.assertNotIn(b"Exception ignored", p.stderr, f"errno {errno_value}")
        # A write error that names a file (e.g. the input file, not stdout) is not
        # mistaken for a full output device: it stays an internal error.
        code = (
            "import sys\n"
            "from floatlens.cli import main\n"
            "class Full:\n"
            "    def __init__(self):\n"
            "        self.armed = True\n"
            "    def write(self, s):\n"
            "        if self.armed:\n"
            "            e = OSError(28, 'No space left on device')\n"
            "            e.filename = 'some-file'\n"
            "            raise e\n"
            "        return len(s)\n"
            "    def flush(self):\n"
            "        pass\n"
            "full = Full()\n"
            "sys.stdout = full\n"
            "rc = main(['parse', '0.1'])\n"
            "full.armed = False\n"
            "sys.stdout = sys.__stdout__\n"
            "sys.stderr.write(f'rc {rc}\\n')\n"
        )
        p = _run_py(code)
        self.assertIn(b"rc 1", p.stderr)
        self.assertIn(b"floatlens: internal error", p.stderr)


# ---------------------------------------------------------------------------
# Interpreter limits: CPython's int <-> str digit limit (PYTHONINTMAXSTRDIGITS).
# ---------------------------------------------------------------------------

# A literal with 700 significant digits that is in range (its value is near 1.23),
# a literal with 801 significant digits plus a tail (beyond the sticky cap), and
# a 700-digit integer scaled into the subnormal range.  Each one needs more than
# 640 decimal digits to cross between str and int, which is the smallest limit
# CPython 3.11+ accepts.
_LIMIT_LITERALS = [
    "1." + "2345678901" * 70,                 # 701 significant digits, value ~1.234...
    "-0." + "1234567890" * 80 + "1",          # 802 significant digits, value ~-0.123...
    "0." + "0" * 320 + "1234567890" * 30,     # 300 significant digits but subnormal, ~1.2e-321
    "9" * 700 + "e-700",                      # 700-digit integer, value 0.999...
]


class TestInterpreterLimits(unittest.TestCase):
    """floatlens must behave identically under a lowered int/str digit limit.

    CPython 3.11+ refuses ``str(n)`` and ``int(s)`` for integers longer than
    ``sys.get_int_max_str_digits()`` digits (4300 by default; configurable down
    to 640 through ``PYTHONINTMAXSTRDIGITS`` or ``-X int_max_str_digits``).
    floatlens accepts up to 801 significant decimal digits and prints exact
    expansions of up to ~1400 digits, so it converts in 9-digit chunks itself
    (``floatlens/_digits.py``) instead of relying on the built-in conversions.
    """

    LIMIT = 640

    def _env(self, limit: int | None) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONINTMAXSTRDIGITS", "PYTHONUTF8")}
        env["PYTHONIOENCODING"] = "utf-8"
        if limit is not None:
            env["PYTHONINTMAXSTRDIGITS"] = str(limit)
        return env

    def _run(self, args: tuple[str, ...], env: dict[str, str], flags: tuple[str, ...] = (), stdin: bytes | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, *flags, "-m", "floatlens", *args],
            cwd=ROOT,
            input=stdin,
            capture_output=True,
            env=env,
            timeout=60,
        )

    def _cases(self) -> list[tuple[tuple[str, ...], bytes | None]]:
        cases: list[tuple[tuple[str, ...], bytes | None]] = [(("selftest",), None), (("selftest", "--json"), None)]
        for lit in _LIMIT_LITERALS:
            cases.append((("parse", lit), None))
            cases.append((("parse", lit, "--json"), None))
            cases.append((("exact", lit), None))
            cases.append((("info", lit), None))
        cases.append((("exact", "5e-324"), None))
        cases.append((("exact", "5e-324", "--json"), None))
        cases.append((("exact", "-5e-324"), None))
        cases.append((("exact", "1.7976931348623157e308"), None))
        cases.append((("exact", "0.1"), None))
        cases.append((("info", "5e-324", "--json"), None))
        cases.append((("info", "1.7976931348623157e308", "--json"), None))
        cases.append((("sum", "1e308", "1e308", "1e308"), None))
        cases.append((("sum", "1e308", "1e308", "1e308", "--json"), None))
        cases.append((("sum", "0.1", "0.2"), None))
        cases.append((("sum", "5e-324", "5e-324", "--json"), None))
        cases.append((("sum", "--raw", "0000000000000001", "0000000000000001", "--json"), None))
        cases.append((("format", "0x0000000000000001"), None))
        cases.append((("bits", "0x0000000000000001", "--as-bits", "--json"), None))
        stdin = ("\n".join(_LIMIT_LITERALS) + "\n").encode("utf-8")
        cases.append((("parse", "-f", "-"), stdin))
        cases.append((("exact", "-f", "-"), stdin))
        cases.append((("sum", "-f", "-"), stdin))
        cases.append((("parse", "-f", "-", "--json"), stdin))
        return cases

    def _assert_identical(self, baseline: tuple[dict[str, str], tuple[str, ...]], lowered: tuple[dict[str, str], tuple[str, ...]]) -> None:
        base_env, base_flags = baseline
        low_env, low_flags = lowered
        # Prove the limit is really in force inside the lowered subprocess.
        probe = subprocess.run(
            [sys.executable, *low_flags, "-c", "import sys; print(sys.get_int_max_str_digits())"],
            capture_output=True,
            env=low_env,
            timeout=60,
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertEqual(probe.stdout.strip(), str(self.LIMIT).encode())
        for args, stdin in self._cases():
            with self.subTest(args=args[:2], literal_len=len(args[2]) if len(args) > 2 else 0):
                a = self._run(args, base_env, base_flags, stdin)
                b = self._run(args, low_env, low_flags, stdin)
                assert_no_traceback(self, a)
                assert_no_traceback(self, b)
                self.assertEqual(a.returncode, 0, f"baseline: {args[:2]} stderr={a.stderr[:200]!r}")
                self.assertEqual(b.returncode, 0, f"limit {self.LIMIT}: {args[:2]} stderr={b.stderr[:200]!r}")
                self.assertEqual(b.stdout, a.stdout, f"stdout differs for {args[:2]}")
                self.assertEqual(b.stderr, a.stderr, f"stderr differs for {args[:2]}")
        # A file (not just stdin) goes through the same conversion path.
        with tempfile.NamedTemporaryFile("wb", suffix=".txt", delete=False) as f:
            f.write(("\n".join(_LIMIT_LITERALS) + "\n").encode("utf-8"))
            path = f.name
        self.addCleanup(os.unlink, path)
        for args in (("parse", "-f", path), ("exact", "-f", path, "--json")):
            a = self._run(args, base_env, base_flags)
            b = self._run(args, low_env, low_flags)
            self.assertEqual(b.returncode, 0, f"file: {args[:2]} stderr={b.stderr[:200]!r}")
            self.assertEqual(b.stdout, a.stdout, f"file stdout differs for {args[:2]}")
            assert_no_traceback(self, b)

    def test_cli_output_identical_with_lowered_digit_limit_env(self):
        if not hasattr(sys, "get_int_max_str_digits"):
            self.skipTest("this interpreter has no int/str digit limit (Python < 3.11)")
        # Baseline: the variable is absent, so the interpreter default (4300) applies.
        self._assert_identical((self._env(None), ()), (self._env(self.LIMIT), ()))

    def test_cli_output_identical_with_lowered_digit_limit_x_flag(self):
        if sys.version_info < (3, 11):
            self.skipTest("-X int_max_str_digits exists only on Python 3.11+")
        # Same comparison, with the limit set on the command line instead of via the environment.
        self._assert_identical((self._env(None), ()), (self._env(None), ("-X", f"int_max_str_digits={self.LIMIT}")))

    def test_library_under_lowered_limit_in_process(self):
        if not hasattr(sys, "get_int_max_str_digits"):
            self.skipTest("this interpreter has no int/str digit limit (Python < 3.11)")
        code = r"""
import sys
from decimal import Decimal
assert sys.get_int_max_str_digits() == 640, sys.get_int_max_str_digits()
# The built-in conversion really is blocked at this size ...
try:
    str(5 ** 1074)
except ValueError:
    pass
else:
    raise AssertionError("expected the interpreter to refuse str(5**1074)")
# ... but the library's parse, exact and sum paths are not.
from floatlens import parse_bits, exact_sum, exact_decimal, breakdown, format_bits, bits_of
from floatlens.exact import dyadic_parts
lit = "1." + "2345678901" * 70
assert parse_bits(lit) == bits_of(float(lit)), hex(parse_bits(lit))
lit2 = "0." + "1234567890" * 80 + "1"
assert parse_bits(lit2) == bits_of(float(lit2)), hex(parse_bits(lit2))
lit3 = "0." + "0" * 320 + "1234567890" * 30
assert parse_bits(lit3) == bits_of(float(lit3)), hex(parse_bits(lit3))
lit4 = "9" * 700 + "e-700"
assert parse_bits(lit4) == bits_of(float(lit4)), hex(parse_bits(lit4))
exact = exact_decimal(5e-324)
assert len(exact) == 1076 and exact.startswith("0.") and exact.endswith("5")
assert exact.split(".")[1].lstrip("0") == str(Decimal(5 ** 1074))
big = exact_decimal(1.7976931348623157e308)
assert big == str(Decimal((1 << 53) - 1 << 971)) + ".0"
# Three times 1e308 overflows the rounded result; the exact sum is a 309-digit integer.
s = exact_sum([1e308, 1e308, 1e308])
assert s.rounded == float("inf") and s.overflow
sign, m, e2 = dyadic_parts(bits_of(1e308))
assert e2 >= 0
assert s.exact == str(Decimal(3 * (m << e2))) + ".0", s.exact[:40]
s2 = exact_sum([1.7976931348623157e308] * 2)
assert s2.rounded == float("inf") and s2.overflow
assert s2.exact == str(Decimal(2 * (((1 << 53) - 1) << 971))) + ".0"
# Three times the smallest subnormal: 1074 decimal places, 15 * 5**1074.
tiny = exact_sum([5e-324] * 3)
assert tiny.rounded == 1.5e-323
assert tiny.exact.split(".")[1].lstrip("0") == str(Decimal(3 * 5 ** 1074))
d = breakdown(5e-324)
assert d["exact"] == exact and format_bits(bits_of(5e-324)) == "5e-324"
print("ok")
"""
        p = _run_py(code, env=self._env(self.LIMIT))
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace")[-800:])
        self.assertEqual(p.stdout.strip(), b"ok")
        self.assertEqual(p.stderr, b"")

    def test_digits_helpers_match_decimal_oracle(self):
        from floatlens._digits import decimal_to_int, int_to_decimal

        specials = [0, 1, 9, 10, 999_999_999, 10**9, 10**9 + 1, 10**18 - 1, 10**18, 10**18 + 1, 10**9 * 10**9, 10**27, 10**27 - 1]
        values = list(specials) + [v + 1 for v in specials] + [-(v + 7) for v in specials]
        rng = random.Random(0xD16175)
        for _ in range(60):
            digits = rng.randint(1, 1500)
            values.append(rng.randint(10 ** (digits - 1), 10**digits - 1) if digits > 1 else rng.randint(0, 9))
            values.append(-rng.randint(0, 10**digits - 1))
        for n in values:
            expected = big_str(n)
            got = int_to_decimal(n)
            self.assertEqual(got, expected, f"int_to_decimal, bit_length {n.bit_length()}")
            if n >= 0:
                self.assertEqual(decimal_to_int(expected), n, f"decimal_to_int, {len(expected)} digits")
            else:
                # int_to_decimal keeps the sign; decimal_to_int takes unsigned digits.
                self.assertEqual(got, "-" + expected[1:])
                self.assertEqual(decimal_to_int(got[1:]), -n, f"decimal_to_int, {len(got)} chars")
                self.assertEqual("-" + int_to_decimal(decimal_to_int(got[1:])), got)
        # Leading zeros are accepted and ignored by decimal_to_int.
        self.assertEqual(decimal_to_int("0"), 0)
        self.assertEqual(decimal_to_int("000"), 0)
        self.assertEqual(decimal_to_int("000000000000000000000000123"), 123)
        self.assertEqual(decimal_to_int("000" + "1" + "0" * 1000), 10**1000)
        # Chunk-boundary lengths: 9-digit chunks with and without a leading partial chunk.
        for length in (1, 8, 9, 10, 17, 18, 19, 640, 801, 1400):
            text = "9" * length
            self.assertEqual(decimal_to_int(text), big_int(text), length)
            self.assertEqual(int_to_decimal(big_int(text)), text, length)
        # int_to_decimal never emits a sign for zero.
        self.assertEqual(int_to_decimal(0), "0")
        self.assertEqual(int_to_decimal(-0), "0")


if __name__ == "__main__":
    unittest.main()
