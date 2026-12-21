"""Tests for floatlens.decimal_parse: the strict grammar and exact rounding."""
from __future__ import annotations

import math
import random
import re
import unittest
from fractions import Fraction

from tests.support import big_int, big_str, cpython_bits, random_bits, random_decimal_string

from floatlens.bits import POS_INF, QNAN, SIGN_MASK, bits_of, float_of
from floatlens.decimal_parse import MAX_SIGNIFICANT_DIGITS, ParseError, parse, parse_bits


def bits(text: str) -> int:
    return parse_bits(text)


def exact_decimal_of_fraction(value: Fraction) -> str:
    """Exact finite decimal spelling of a dyadic rational (denominator a power of two)."""
    num, den = value.numerator, value.denominator
    if den & (den - 1):
        raise ValueError("not a dyadic rational")
    shift = den.bit_length() - 1
    digits = abs(num) * 5 ** shift
    text = f"{big_str(digits)}e-{shift}"
    return ("-" if num < 0 else "") + text


def perturb(text: str, delta: int) -> str:
    """Add ``delta`` (an integer) to the last decimal unit of a ``<digits>e-<shift>`` spelling."""
    mantissa, _, exp = text.partition("e")
    sign = ""
    if mantissa.startswith("-"):
        sign, mantissa = "-", mantissa[1:]
    return f"{sign}{big_str(big_int(mantissa) + delta)}e{exp}"


def with_nonzero_tail(text: str, zeros: int) -> str:
    """Append a non-zero digit ``zeros`` places beyond the last digit of ``text``.

    ``text`` must be an exact mantissa-exponent spelling ``<digits>e<exp>``.  The
    result is strictly greater in magnitude than ``text`` by 10**(exp - zeros - 1).
    """
    sign = ""
    if text.startswith("-"):
        sign, text = "-", text[1:]
    mantissa, _, exp = text.partition("e")
    new_exp = int(exp) - zeros - 1
    return f"{sign}{mantissa}{'0' * zeros}1e{new_exp}"


class TestBasicValues(unittest.TestCase):
    def test_zero_and_signed_zero(self):
        self.assertEqual(bits("0"), 0)
        self.assertEqual(bits("0.0"), 0)
        self.assertEqual(bits(".0"), 0)
        self.assertEqual(bits("0e999999"), 0)
        self.assertEqual(bits("-0"), SIGN_MASK)
        self.assertEqual(bits("-0.0"), SIGN_MASK)
        self.assertEqual(bits("-0e-999999"), SIGN_MASK)
        self.assertEqual(bits("+0"), 0)
        self.assertEqual(bits("0000.0000"), 0)
        self.assertEqual(bits("-0000.0000"), SIGN_MASK)

    def test_simple_integers_and_fractions(self):
        self.assertEqual(bits("1"), bits_of(1.0))
        self.assertEqual(bits("1.0"), bits_of(1.0))
        self.assertEqual(bits("1."), bits_of(1.0))
        self.assertEqual(bits(".5"), bits_of(0.5))
        self.assertEqual(bits("0.5"), bits_of(0.5))
        self.assertEqual(bits("2"), bits_of(2.0))
        self.assertEqual(bits("10"), bits_of(10.0))
        self.assertEqual(bits("100"), bits_of(100.0))
        self.assertEqual(bits("-1"), bits_of(-1.0))
        self.assertEqual(bits("+1"), bits_of(1.0))
        self.assertEqual(bits("0.1"), 0x3FB999999999999A)
        self.assertEqual(bits("0.2"), 0x3FC999999999999A)
        self.assertEqual(bits("0.3"), 0x3FD3333333333333)
        self.assertEqual(bits("0.25"), bits_of(0.25))
        self.assertEqual(bits("0.125"), bits_of(0.125))

    def test_exponent_forms(self):
        self.assertEqual(bits("1e2"), bits_of(100.0))
        self.assertEqual(bits("1E2"), bits_of(100.0))
        self.assertEqual(bits("1e+2"), bits_of(100.0))
        self.assertEqual(bits("1E+2"), bits_of(100.0))
        self.assertEqual(bits("1e-2"), bits_of(0.01))
        self.assertEqual(bits("1E-2"), bits_of(0.01))
        self.assertEqual(bits("100e-2"), bits_of(1.0))
        self.assertEqual(bits("0.01e2"), bits_of(1.0))
        self.assertEqual(bits(".5e1"), bits_of(5.0))
        self.assertEqual(bits("1.e2"), bits_of(100.0))
        self.assertEqual(bits("1e0"), bits_of(1.0))
        self.assertEqual(bits("1e0000000000000000000000002"), bits_of(100.0))
        self.assertEqual(bits("1e+0000000000000000000000002"), bits_of(100.0))
        self.assertEqual(bits("1e-0000000000000000000000002"), bits_of(0.01))

    def test_negative_values(self):
        for text in ("1", "1.5", "0.1", "1e10", "1e-10", "3.141592653589793"):
            self.assertEqual(bits("-" + text), bits(text) | SIGN_MASK)

    def test_specials(self):
        self.assertEqual(bits("inf"), POS_INF)
        self.assertEqual(bits("INF"), POS_INF)
        self.assertEqual(bits("Inf"), POS_INF)
        self.assertEqual(bits("infinity"), POS_INF)
        self.assertEqual(bits("Infinity"), POS_INF)
        self.assertEqual(bits("+inf"), POS_INF)
        self.assertEqual(bits("-inf"), SIGN_MASK | POS_INF)
        self.assertEqual(bits("-Infinity"), SIGN_MASK | POS_INF)
        self.assertEqual(bits("nan"), QNAN)
        self.assertEqual(bits("NaN"), QNAN)
        self.assertEqual(bits("+nan"), QNAN)
        self.assertEqual(bits("-nan"), SIGN_MASK | QNAN)

    def test_parse_returns_float(self):
        self.assertEqual(parse("inf"), float("inf"))
        self.assertEqual(parse("-inf"), float("-inf"))
        self.assertNotEqual(parse("nan"), parse("nan"))
        self.assertEqual(bits_of(parse("0.1")), 0x3FB999999999999A)
        self.assertEqual(bits_of(parse("-0.0")), SIGN_MASK)


class TestRoundingBoundaries(unittest.TestCase):
    def test_midpoint_ties_to_even_integers(self):
        # 2^53 = 9007199254740992; neighbours are 2 apart, midpoints are odd integers.
        self.assertEqual(bits("9007199254740992"), 0x4340000000000000)
        self.assertEqual(bits("9007199254740993"), 0x4340000000000000)  # tie -> even (down)
        self.assertEqual(bits("9007199254740994"), 0x4340000000000001)
        self.assertEqual(bits("9007199254740995"), 0x4340000000000002)  # tie -> even (up)
        self.assertEqual(bits("9007199254740996"), 0x4340000000000002)
        self.assertEqual(bits("9007199254740997"), 0x4340000000000002)  # tie -> even (down)
        self.assertEqual(bits("-9007199254740993"), SIGN_MASK | 0x4340000000000000)

    def test_midpoint_at_one_plus_half_ulp(self):
        # 1 + 2^-53 is exactly halfway between 1.0 and 1.0000000000000002; 1.0 is even.
        tie = exact_decimal_of_fraction(Fraction(1) + Fraction(1, 1 << 53))
        self.assertEqual(bits(tie), bits_of(1.0))
        self.assertEqual(bits(perturb(tie, 1)), bits_of(1.0) + 1)
        self.assertEqual(bits(perturb(tie, -1)), bits_of(1.0))
        # Append a tiny non-zero tail far beyond the midpoint's digits: strictly above the tie.
        self.assertEqual(bits(with_nonzero_tail(tie, 400)), bits_of(1.0) + 1)
        self.assertEqual(bits(with_nonzero_tail(tie, 5)), bits_of(1.0) + 1)
        # 1 + 3*2^-53 is halfway between 1.0000000000000002 and 1.0000000000000004; lower is odd.
        tie2 = exact_decimal_of_fraction(Fraction(1) + Fraction(3, 1 << 53))
        self.assertEqual(bits(tie2), bits_of(1.0) + 2)
        # One decimal unit below the tie falls to the odd lower neighbour; above stays at the even one.
        self.assertEqual(bits(perturb(tie2, -1)), bits_of(1.0) + 1)
        self.assertEqual(bits(perturb(tie2, 1)), bits_of(1.0) + 2)

    def test_exact_powers_of_two(self):
        for k in range(-1074, 1024):
            expected = bits_of(2.0 ** k)
            if k >= 0:
                text = str(2 ** k)
            else:
                text = f"{big_str(5 ** (-k))}e{k}"
            self.assertEqual(bits(text), expected, f"2**{k}")

    def test_overflow_boundary(self):
        max_bits = 0x7FEFFFFFFFFFFFFF
        # Exact tie 2^1024 - 2^970 = 1.797...936174e308 rounds to even -> infinity.
        tie = "1.79769313486231580793728971405303415079934132710037826936174e308"
        below = "1.79769313486231580793728971405303415079934132710037826936173e308"
        self.assertEqual(bits(tie), POS_INF)
        self.assertEqual(bits(below), max_bits)
        self.assertEqual(bits("-" + tie), SIGN_MASK | POS_INF)
        self.assertEqual(bits("-" + below), SIGN_MASK | max_bits)
        # Classic decimal spellings around the boundary.
        self.assertEqual(bits("1.7976931348623157e308"), max_bits)
        self.assertEqual(bits("1.7976931348623158e308"), max_bits)
        self.assertEqual(bits("1.7976931348623159e308"), POS_INF)

    def test_underflow_boundary(self):
        # 2^-1075 is the exact underflow tie; it rounds to even -> +0.0.
        tie = exact_decimal_of_fraction(Fraction(1, 1 << 1075))
        self.assertEqual(bits(tie), 0)
        self.assertEqual(bits("-" + tie), SIGN_MASK)
        above = perturb(tie, 1)
        below = perturb(tie, -1)
        self.assertEqual(bits(above), 1)
        self.assertEqual(bits(below), 0)
        self.assertEqual(bits("-" + above), SIGN_MASK | 1)
        self.assertEqual(bits("-" + below), SIGN_MASK)
        # Short spellings either side.
        self.assertEqual(bits("2.4703282292062327e-324"), 0)
        self.assertEqual(bits("2.4703282292062328e-324"), 1)

    def test_subnormal_grid_ties(self):
        # Subnormals are k * 2^-1074; midpoints are odd multiples of 2^-1075.
        # 3 * 2^-1075 = 1.5 * 2^-1074 -> tie between subnormal 1 and 2 -> even = 2.
        tie1 = exact_decimal_of_fraction(Fraction(3, 1 << 1075))
        self.assertEqual(bits(tie1), 2)
        self.assertEqual(bits("-" + tie1), SIGN_MASK | 2)
        # 5 * 2^-1075 = 2.5 * 2^-1074 -> tie between 2 and 3 -> even = 2.
        tie2 = exact_decimal_of_fraction(Fraction(5, 1 << 1075))
        self.assertEqual(bits(tie2), 2)
        # Largest subnormal / smallest normal midpoint: (2^52 - 1/2) * 2^-1074.
        # 2^52 - 1 is odd, the smallest normal is even -> tie picks the normal.
        top = exact_decimal_of_fraction(Fraction(2 * (1 << 52) - 1, 1 << 1075))
        self.assertEqual(bits(top), 1 << 52)
        self.assertEqual(bits("2.2250738585072011e-308"), (1 << 52) - 1)
        self.assertEqual(bits("2.2250738585072012e-308"), 1 << 52)
        self.assertEqual(bits("2.2250738585072013e-308"), 1 << 52)
        self.assertEqual(bits("2.2250738585072009e-308"), (1 << 52) - 1)
        # Subnormal midpoint ties at several positions: odd subnormal index k sits between
        # k-1 and k+1; (k + 0.5) * 2^-1074 goes to whichever neighbour has an even index.
        for k in (1, 3, 5, 7, 101, 1001, 12345):
            mid = exact_decimal_of_fraction(Fraction(2 * k + 1, 1 << 1075))
            expected = k + 1 if (k + 1) % 2 == 0 else k - 1
            self.assertEqual(bits(mid), expected, f"midpoint above subnormal {k}")


class TestLargeAndHostileLiterals(unittest.TestCase):
    def test_long_literal_10000_digits(self):
        text = "1." + "0" * 9998 + "1"
        self.assertEqual(bits(text), cpython_bits(text))
        text = "0." + "0" * 5000 + "1"
        self.assertEqual(bits(text), cpython_bits(text))

    def test_repeating_long_literal(self):
        text = "1." + "22222222222222222222222222222222222222222222222222" * 100
        self.assertEqual(bits(text), cpython_bits(text))

    def test_digits_beyond_cap(self):
        # 800 significant digits then a sticky tail must behave like the full value.
        stem = "1." + "2345678901" * 80
        self.assertEqual(bits(stem + "1e-1"), cpython_bits(stem + "1e-1"))
        self.assertEqual(bits(stem + "0" * 500 + "1"), cpython_bits(stem + "0" * 500 + "1"))
        self.assertEqual(bits(stem + "0" * 500), cpython_bits(stem + "0" * 500))
        stem2 = "0." + "1234567890" * 80  # 800 fractional digits
        self.assertEqual(bits(stem2), cpython_bits(stem2))
        self.assertEqual(bits(stem2 + "1"), cpython_bits(stem2 + "1"))
        self.assertEqual(bits(stem2 + "9" * 50), cpython_bits(stem2 + "9" * 50))

    def test_huge_exponents_are_cheap_and_correct(self):
        self.assertEqual(bits("1e999999999"), POS_INF)
        self.assertEqual(bits("-1e999999999"), SIGN_MASK | POS_INF)
        self.assertEqual(bits("1e-999999999"), 0)
        self.assertEqual(bits("-1e-999999999"), SIGN_MASK)
        self.assertEqual(bits("1e" + "9" * 5000), POS_INF)
        self.assertEqual(bits("1e-" + "9" * 5000), 0)
        self.assertEqual(bits("0e999999999"), 0)
        self.assertEqual(bits("0e-999999999"), 0)
        self.assertEqual(bits("1e" + "9" * 100000), POS_INF)
        self.assertEqual(bits("1e-" + "9" * 100000), 0)
        self.assertEqual(bits("1e" + "0" * 100000 + "2"), bits_of(100.0))
        self.assertEqual(bits("1e-" + "0" * 100000 + "2"), bits_of(0.01))

    def test_overlong_significant_with_huge_exponent(self):
        self.assertEqual(bits("1" + "0" * 1000 + "e-1000"), bits_of(1.0))
        self.assertEqual(bits("1" + "0" * 1000 + "e-1001"), bits_of(0.1))
        self.assertEqual(bits("0." + "0" * 5000 + "1e5001"), bits_of(1.0))
        self.assertEqual(bits("0." + "0" * 5000 + "1e5000"), bits_of(0.1))
        self.assertEqual(bits("0." + "0" * 5000 + "1e-5000"), 0)

    def test_leading_zeros_do_not_count_as_significant(self):
        self.assertEqual(bits("0." + "0" * 3 + "5e3"), bits_of(0.5))
        self.assertEqual(bits("0." + "0" * 10000 + "5"), 0)
        self.assertEqual(bits("0" * 10000 + "1e-10000"), 0)
        self.assertEqual(bits("0" * 10000 + "1e10000"), POS_INF)
        self.assertEqual(bits("0." + "0" * 800 + "1e800"), bits_of(0.1))

    def test_cap_constant(self):
        self.assertEqual(MAX_SIGNIFICANT_DIGITS, 800)

    def test_sticky_tail_beyond_cap_just_above_midpoint(self):
        # Regression: midpoints between adjacent subnormals near 2**-1022 need up to
        # 1075 decimal places (~770 significant digits once trailing zeros are stripped).
        # A literal with more than 800 significant digits sitting just above such a
        # midpoint must still round up; dropping the tail silently rounded down.
        for k in (0x112233445566, 0xABCDEF0123456):
            x = float_of(k)
            up = math.nextafter(x, math.inf)
            mid = (Fraction(x) + Fraction(up)) / 2
            base = exact_decimal_of_fraction(mid)
            mantissa, _, exp = base.partition("e")
            exp = int(exp)
            # Make the midpoint have > 800 significant digits by appending zeros
            # (adjusting the exponent so the value is unchanged), then add a tiny
            # non-zero tail beyond digit 800.
            stretched = mantissa + "0" * 200
            stretched_exp = exp - 200
            # Add a tiny non-zero tail beyond digit 800: 200 zeros from stretching
            # plus 200 more, with the exponent shifted to match (value = stretched
            # + 10**(stretched_exp - 201)).
            text = f"{stretched}{'0' * 200}1e{stretched_exp - 201}"
            self.assertGreater(len(text.split("e")[0].lstrip("-").lstrip("0")), MAX_SIGNIFICANT_DIGITS)
            self.assertEqual(bits(text), bits_of(up), text[:70])
            self.assertEqual(bits("-" + text), bits_of(-up), text[:70])
            # And the exact stretched midpoint itself still ties to even (k is even here).
            self.assertEqual(bits(f"{stretched}e{stretched_exp}"), k, f"{k:#x}")
            # One decimal unit below the stretched midpoint -> x.
            self.assertEqual(bits(perturb(f"{stretched}e{stretched_exp}", -1)), k, f"{k:#x}")


class TestRejected(unittest.TestCase):
    def assertRejected(self, text):
        with self.assertRaises(ParseError, msg=f"should reject {text!r}"):
            parse_bits(text)

    def test_rejected_literals(self):
        bad = [
            "", " ", "\t", "\n", " 1", "1 ", " 1 ", "\t1.5\n",
            "1e", "1E", "1e+", "1e-", ".", ".e1", "e1", "e", "+", "-", "+.", "-.",
            "1.2.3", "1..2", "..1", "1e2e3", "1e2.5", "0x10", "0x1p3", "1d5", "1f",
            "1_000", "1,000", "1 000", "\u0661", "\uff11", "1\u0662", "NaN(", "nan(1)",
            "infinityx", "inf inity", "inf1", "nana", "snan", "qnan", "1e+-2", "1e--2",
            "++1", "--1", "12abc", "abc", "1e2 ", " 1e2", "1.\u00a0", "\u00a01", "1e\u0661",
            "1\n", "\n1", "1\x002", "+-1", "-+1", "1e2.0", "INFINITY ", " inf", "NAN ",
            "1e 2", "0b101", "0o17", "1_0.5", "1.0_0", "1.5f", "1.5L",
        ]
        for text in bad:
            self.assertRejected(text)

    def test_rejects_non_string(self):
        for value in (b"1.0", None, 1.0, 1, ["1"]):
            with self.assertRaises(ParseError):
                parse_bits(value)  # type: ignore[arg-type]

    def test_parse_error_is_value_error(self):
        self.assertTrue(issubclass(ParseError, ValueError))
        with self.assertRaises(ValueError):
            parse("nope")

    def test_accepted_edge_syntax(self):
        self.assertEqual(bits("+0.0"), 0)
        self.assertEqual(bits("000000000000000000000.5"), bits_of(0.5))
        self.assertEqual(bits("5e-00000000000000000000001"), bits_of(0.5))
        self.assertEqual(bits("0.0000000000000000000000000000001e31"), bits_of(1.0))
        self.assertEqual(bits("1." + "0" * 400), bits_of(1.0))
        self.assertEqual(bits("+.5"), bits_of(0.5))
        self.assertEqual(bits("-.5"), bits_of(-0.5))
        self.assertEqual(bits("5."), bits_of(5.0))
        self.assertEqual(bits("-5."), bits_of(-5.0))


class TestOracleDifferential(unittest.TestCase):
    """Compare parse_bits against CPython's strtod on random in-grammar literals."""

    def test_random_decimals_match_cpython(self):
        rng = random.Random(0xF10A7)
        for i in range(3000):
            text = random_decimal_string(rng)
            self.assertEqual(bits(text), cpython_bits(text), f"case {i}: {text!r}")

    def test_random_decimals_full_range(self):
        rng = random.Random(0xF10A8)
        for i in range(3000):
            ndig = rng.randint(1, 30)
            digits = "".join(rng.choice("0123456789") for _ in range(ndig)).lstrip("0") or "1"
            exp = rng.randint(-360, 330)
            sign = rng.choice(["", "-", "+"])
            style = rng.random()
            if style < 0.34:
                text = f"{digits}e{exp:+d}"
            elif style < 0.67:
                text = f"{digits[0]}.{digits[1:]}e{exp:+d}" if len(digits) > 1 else f"{digits}.0e{exp:+d}"
            else:
                point = rng.randint(1, len(digits))
                text = f"{digits[:point]}.{digits[point:]}" if point < len(digits) else f"{digits}."
            self.assertEqual(bits(sign + text), cpython_bits(sign + text), f"case {i}: {sign + text!r}")

    def test_midpoints_between_random_neighbours(self):
        """Exact midpoints between random finite floats must tie to the even pattern."""
        rng = random.Random(0xF10A9)
        checked = 0
        while checked < 120:
            b = random_bits(rng, "normal")
            x = float_of(b)
            up = math.nextafter(x, math.inf)
            if not math.isfinite(up):
                continue
            mid = (Fraction(x) + Fraction(up)) / 2
            text = exact_decimal_of_fraction(mid)
            got = bits(text)
            self.assertIn(got, (bits_of(x), bits_of(up)), text[:70])
            # A tie picks the even mantissa: either it is exactly a power of two boundary
            # (even pattern is the upper one), or the lower pattern is odd and the upper even.
            if bits_of(x) & 1:
                self.assertEqual(got, bits_of(up), f"tie must pick the even mantissa: {text[:70]}")
            else:
                self.assertEqual(got, bits_of(x), f"tie must pick the even mantissa: {text[:70]}")
            checked += 1

    def test_adjacent_to_midpoints(self):
        rng = random.Random(0xF10AA)
        checked = 0
        while checked < 80:
            b = random_bits(rng, "subnormal") & ~SIGN_MASK  # positive subnormals only
            x = float_of(b)
            up = math.nextafter(x, math.inf)
            mid = (Fraction(x) + Fraction(up)) / 2
            text = exact_decimal_of_fraction(mid)
            # A tiny non-zero tail far beyond the midpoint's digits: strictly above the tie.
            self.assertEqual(bits(with_nonzero_tail(text, 300)), bits_of(up), text[:70])
            # One decimal unit below the midpoint -> strictly below -> x.
            self.assertEqual(bits(perturb(text, -1)), bits_of(x), text[:70])
            # The mirrored negative case behaves symmetrically.
            self.assertEqual(bits("-" + with_nonzero_tail(text, 300)), bits_of(-up), text[:70])
            self.assertEqual(bits("-" + perturb(text, -1)), bits_of(-x), text[:70])
            checked += 1


# ---------------------------------------------------------------------------
# A third, exact-arithmetic oracle
# ---------------------------------------------------------------------------
#
# The differential tests above take their expected answer from CPython's
# ``float()``.  The class below does not rely on any float rounding at all: it
# turns the literal into an exact ``Fraction`` and compares it, with integer
# arithmetic only, against the two binary64 values that straddle it.  The
# reference uses a different classification (bit-length estimate, normal and
# subnormal grids, explicit overflow and underflow thresholds) from
# ``floatlens.rounding``, and no code from the package under test.

_LITERAL_SHAPE = re.compile(r"([+-]?)(?:(\d+)(?:\.(\d*))?|\.(\d+))(?:[eE]([+-]?\d+))?\Z", re.ASCII)

_MAX_FINITE_BITS = 0x7FEF_FFFF_FFFF_FFFF
_MAX_FINITE_SIGNIFICAND = (1 << 53) - 1
_SMALLEST_NORMAL = 1 << 52          # 2**-1022, in units of 2**-1074


def exact_value_of_literal(text: str) -> tuple[int, Fraction]:
    """``(sign_bit, magnitude)`` of an ordinary decimal literal, as exact numbers."""
    match = _LITERAL_SHAPE.match(text)
    if match is None:
        raise ValueError(f"not an ordinary decimal literal: {text!r}")
    sign_text, int_part, frac_part, bare_frac, exp_text = match.groups()
    if bare_frac is not None:            # ".5" form
        int_part, frac_part = "", bare_frac
    frac_part = frac_part or ""
    digits = (int_part + frac_part).lstrip("0")
    sign_bit = SIGN_MASK if sign_text == "-" else 0
    if not digits:
        return sign_bit, Fraction(0)
    exponent = (big_int(exp_text) if exp_text is not None else 0) - len(frac_part)
    mantissa = big_int(digits)
    if exponent >= 0:
        return sign_bit, Fraction(mantissa * 10 ** exponent)
    return sign_bit, Fraction(mantissa, 10 ** (-exponent))


def exact_rounded_bits(sign_bit: int, magnitude: Fraction) -> int:
    """Correctly rounded binary64 pattern (nearest, ties to even) of an exact magnitude."""
    num, den = magnitude.numerator, magnitude.denominator
    if num == 0:
        return sign_bit
    # k = floor(log2(num / den)), from the bit lengths and one comparison.
    k = num.bit_length() - den.bit_length()
    if k >= 0:
        if num < den << k:
            k -= 1
    elif num << (-k) < den:
        k -= 1
    # Now 2**k <= num/den < 2**(k+1).
    if k > 1023:
        return sign_bit | POS_INF
    if k >= -1022:
        # Normal range: the grid spacing is 2**(k-52), and the quotient lies in
        # [2**52, 2**53).  Compare twice the remainder with the divisor.
        shift = 52 - k
        if shift >= 0:
            numerator, divisor = num << shift, den
        else:
            numerator, divisor = num, den << (-shift)
        quotient, remainder = divmod(numerator, divisor)
        if 2 * remainder > divisor or (2 * remainder == divisor and quotient & 1):
            quotient += 1
        if quotient == 1 << 53:          # rounded up to the next binade
            quotient = 1 << 52
            k += 1
            if k > 1023:
                return sign_bit | POS_INF
        return sign_bit | ((k + 1023) << 52) | (quotient - (1 << 52))
    # Subnormal range (and the boundary with normals): work in units of 2**-1074.
    units, remainder = divmod(num << 1074, den)
    if 2 * remainder > den or (2 * remainder == den and units & 1):
        units += 1
    if units == 0:
        return sign_bit
    if units < _SMALLEST_NORMAL:
        return sign_bit | units            # biased exponent field is zero
    # The only other possibility is units == _SMALLEST_NORMAL: the smallest
    # normal, whose exponent field is 1 and whose fraction is 0.
    return sign_bit | (1 << 52)


#: The sticky tail in ``decimal_parse`` relies on this bound: every binary64
#: rounding midpoint has at most this many significant decimal digits.
_MIDPOINT_DIGIT_BOUND = 768


def _pair_midpoint_units(k: int) -> tuple[int, int]:
    """Exact midpoint of the finite patterns ``k`` and ``k + 1`` as ``(u, p)``.

    Returns the odd integer ``u`` and exponent ``p`` with
    ``midpoint == u * 2**p``.  Adjacent finite patterns are either in the
    same exponent class (the significands add) or straddle a power of two,
    where the next pattern has the larger exponent and the smaller one is
    the all-ones significand; after scaling to the smaller exponent one
    significand is even and the other odd, so ``u`` is odd.
    """
    biased = (k >> 52) & 0x7FF
    frac = k & ((1 << 52) - 1)
    m, e2 = (frac, -1074) if biased == 0 else ((1 << 52) | frac, biased - 1075)
    biased2 = ((k + 1) >> 52) & 0x7FF
    frac2 = (k + 1) & ((1 << 52) - 1)
    m2, e2b = (frac2, -1074) if biased2 == 0 else ((1 << 52) | frac2, biased2 - 1075)
    if e2b == e2:
        u = m + m2
    elif e2b == e2 + 1:
        u = m + (m2 << 1)
    else:
        raise AssertionError((k, e2, e2b))
    if u % 2 == 0:
        raise AssertionError(("midpoint significand is not odd", k))
    return u, e2 - 1


def _pair_midpoint_text(k: int) -> tuple[str, int]:
    """Exact decimal spelling ``<mantissa>e<exp>`` of the midpoint of ``k`` and ``k + 1``.

    Returns the text and its number of significant digits.  The spelling is
    the integer ``u * 2**p`` written out: ``u << p`` for ``p >= 0`` and
    ``(u * 5**-p) e p`` for ``p < 0``.
    """
    u, p = _pair_midpoint_units(k)
    if p >= 0:
        text = big_str(u << p) + "e0"
    else:
        text = big_str(u * 5 ** (-p)) + f"e{p}"
    return text, len(text.partition("e")[0].rstrip("0"))


def _midpoint_text(bits_value: int) -> str:
    """Exact decimal spelling of the midpoint between ``bits_value`` and the next float up.

    ``bits_value`` must be a finite positive pattern other than the largest
    finite value.  If it encodes ``m * 2**e`` (normal or subnormal), the
    midpoint is the odd multiple ``(2*m + 1) * 2**(e - 1)``.
    """
    biased = bits_value >> 52
    fraction = bits_value & ((1 << 52) - 1)
    if biased == 0:                        # subnormal: m * 2**-1074
        odd, power = 2 * fraction + 1, -1075
    else:                                  # normal: (2**52 + fraction) * 2**(biased - 1075)
        odd, power = 2 * ((1 << 52) + fraction) + 1, biased - 1076
    return exact_decimal_of_fraction(Fraction(odd) * Fraction(2) ** power)


class TestExactRationalOracle(unittest.TestCase):
    """parse_bits against an exact-Fraction reference (no float rounding involved)."""

    def assertOracle(self, text: str) -> None:
        sign_bit, magnitude = exact_value_of_literal(text)
        expected = exact_rounded_bits(sign_bit, magnitude)
        shown = text if len(text) <= 60 else f"{text[:40]}... ({len(text)} chars)"
        self.assertEqual(cpython_bits(text), expected, f"the exact oracle itself disagrees with CPython on {shown!r}")
        self.assertEqual(bits(text), expected, f"parse_bits disagrees with the exact oracle on {shown!r}")

    def test_random_literals_match_exact_oracle(self):
        rng = random.Random(0xE1AC7)
        for _ in range(1200):
            ndig = rng.randint(1, 25)
            digits = "".join(rng.choice("0123456789") for _ in range(ndig))
            sign = rng.choice(["", "", "+", "-"])
            exponent = rng.randint(-330, 310)
            style = rng.random()
            if style < 0.3:
                body = f"{digits}e{exponent}"
            elif style < 0.6:
                body = f"{digits[0]}.{digits[1:]}e{exponent:+d}"
            else:
                point = rng.randint(0, ndig)
                body = digits[:point] + "." + digits[point:]
                if rng.random() < 0.5:
                    body += rng.choice("eE") + rng.choice(["", "+", "-"]) + str(rng.randint(0, 30))
            self.assertOracle(sign + body)

    def test_subnormal_and_underflow_boundary(self):
        rng = random.Random(0xE1AC8)
        for _ in range(500):
            digits = rng.choice("123456789") + "".join(rng.choice("0123456789") for _ in range(rng.randint(0, 20)))
            exponent = rng.randint(-340, -290)
            style = rng.random()
            if style < 0.4:
                text = f"{digits}e{exponent}"
            elif style < 0.7:
                text = f"{digits[0]}.{digits[1:]}e{exponent}"
            else:
                text = "0." + "0" * rng.randint(300, 326) + digits
            self.assertOracle(rng.choice(["", "-", "+"]) + text)
        # Exact subnormal values and the half-way points between them.  One
        # unit of 2**-1074 is the subnormal grid step; the tie with zero is
        # half a unit (2**-1075), and ties round to the even pattern.  For
        # values this small the 64-bit pattern of a positive value is simply
        # its count of 2**-1074 units.
        for count in (0, 1, 2, 3, _SMALLEST_NORMAL - 2, _SMALLEST_NORMAL - 1, _SMALLEST_NORMAL, _SMALLEST_NORMAL + 1, _SMALLEST_NORMAL + 2):
            text = exact_decimal_of_fraction(Fraction(count, 2 ** 1074))
            self.assertOracle(text)
            self.assertOracle("-" + text)
            if count >= 1:
                self.assertOracle(perturb(text, -1))   # just below an exact value
                self.assertOracle(perturb(text, 1))    # just above an exact value
            self.assertEqual(bits(text), count)
            self.assertEqual(bits("-" + text), SIGN_MASK | count)
        # Half-way points between adjacent subnormals (and the last one and
        # the smallest normal): ties go to the even pattern.
        for count in (0, 1, 2, 3, _SMALLEST_NORMAL - 2, _SMALLEST_NORMAL - 1):
            tie = Fraction(2 * count + 1, 2 ** 1075)
            self.assertEqual(tie * 2 ** 1075, 2 * count + 1)  # sanity: it really is a half unit
            text = exact_decimal_of_fraction(tie)
            expected = count if count % 2 == 0 else count + 1
            self.assertEqual(bits(text), expected, text[:60])
            self.assertEqual(bits(perturb(text, -1)), count, text[:60])
            self.assertEqual(bits(perturb(text, 1)), count + 1, text[:60])
            self.assertOracle(text)
            self.assertOracle(perturb(text, -1))
            self.assertOracle(perturb(text, 1))
        # The tie with zero, 2**-1075: rounds to zero (even); just above it,
        # to the smallest subnormal; just below it, to zero.
        underflow_tie = exact_decimal_of_fraction(Fraction(1, 2 ** 1075))
        self.assertEqual(bits(underflow_tie), 0)
        self.assertEqual(bits("-" + underflow_tie), SIGN_MASK)
        self.assertEqual(bits(perturb(underflow_tie, -1)), 0)
        self.assertEqual(bits(perturb(underflow_tie, 1)), 1)
        self.assertEqual(bits("-" + perturb(underflow_tie, 1)), SIGN_MASK | 1)
        self.assertOracle(underflow_tie)
        self.assertOracle(perturb(underflow_tie, -1))
        self.assertOracle(perturb(underflow_tie, 1))

    def test_overflow_boundary(self):
        rng = random.Random(0xE1AC9)
        for _ in range(400):
            ndig = rng.randint(15, 20)
            digits = rng.choice("123456789") + "".join(rng.choice("0123456789") for _ in range(ndig - 1))
            exponent = 308 - (ndig - 1) + rng.randint(-1, 1)
            text = f"{digits[0]}.{digits[1:]}e{exponent}"
            self.assertOracle(rng.choice(["", "-", "+"]) + text)
        # The overflow threshold is the midpoint between the largest finite
        # value and 2**1024: (2**54 - 1) * 2**970.  A tie rounds to the even
        # pattern, which here is the one past the largest finite value: inf.
        threshold = exact_decimal_of_fraction(Fraction((2 ** 54 - 1) << 970))
        for text in (threshold, perturb(threshold, 1), perturb(threshold, -1)):
            self.assertOracle(text)
            self.assertOracle("-" + text)
        self.assertEqual(bits(threshold), POS_INF)
        self.assertEqual(bits(perturb(threshold, -1)), _MAX_FINITE_BITS)
        self.assertEqual(bits("-" + threshold), SIGN_MASK | POS_INF)
        self.assertEqual(bits("-" + perturb(threshold, -1)), SIGN_MASK | _MAX_FINITE_BITS)

    def test_exact_midpoints_and_their_neighbours(self):
        rng = random.Random(0xE1ACA)
        checked = 0
        while checked < 300:
            b = random_bits(rng, "normal") & ~SIGN_MASK
            if b >= _MAX_FINITE_BITS:
                continue                    # its upper neighbour is inf; covered above
            text = _midpoint_text(b)
            # The tie itself picks the even mantissa.
            self.assertOracle(text)
            self.assertOracle("-" + text)
            # One decimal unit either side of the tie rounds to the nearer neighbour.
            self.assertOracle(perturb(text, 1))
            self.assertOracle(perturb(text, -1))
            self.assertEqual(bits(text), b if b % 2 == 0 else b + 1, text[:60])
            self.assertEqual(bits(perturb(text, 1)), b + 1, text[:60])
            self.assertEqual(bits(perturb(text, -1)), b, text[:60])
            # A non-zero tail far to the right of the midpoint's digits.
            self.assertOracle(with_nonzero_tail(text, 300))
            checked += 1

    def test_subnormal_midpoints(self):
        rng = random.Random(0xE1ACB)
        for _ in range(120):
            b = random_bits(rng, "subnormal") & ~SIGN_MASK
            text = _midpoint_text(b)
            self.assertOracle(text)
            self.assertOracle("-" + text)
            self.assertOracle(perturb(text, 1))
            self.assertOracle(perturb(text, -1))
            self.assertEqual(bits(text), b if b % 2 == 0 else b + 1, text[:60])
            self.assertEqual(bits(perturb(text, 1)), b + 1, text[:60])
            self.assertEqual(bits(perturb(text, -1)), b, text[:60])

    def test_long_literals_use_the_sticky_tail_correctly(self):
        """Midpoints spelled with far more than 800 significant digits."""
        rng = random.Random(0xE1ACC)
        checked = 0
        while checked < 25:
            b = random_bits(rng, rng.choice(["normal", "subnormal"])) & ~SIGN_MASK
            if b >= _MAX_FINITE_BITS or b == 0:
                continue
            text = _midpoint_text(b)
            mantissa, _, exp_text = text.partition("e")
            exponent = int(exp_text)
            pad = max(0, 830 - len(mantissa)) + rng.randint(0, 40)
            # The midpoint is mid written as mantissa * 10**exponent.  Spelled
            # out with more than 800 significant digits, strictly above it and
            # strictly below it, the tail must push the rounding to the correct
            # neighbour: the true value is exact, so any round-trip through the
            # 800-digit cut-off either lands on the right side or is wrong.
            above = f"{mantissa}{'0' * pad}1e{exponent - pad - 1}"               # mid + 10**(e - pad - 1)
            below = f"{big_str(big_int(mantissa) - 1)}{'9' * pad}e{exponent - pad}"  # mid - 10**(e - pad)
            for long_text in (above, below):
                self.assertOracle(long_text)
                self.assertOracle("-" + long_text)
            self.assertEqual(bits(above), b + 1, above[:60])
            self.assertEqual(bits(below), b, below[:60])
            checked += 1
        # Random long mantissas (820 to 900 significant digits), every tail
        # non-zero so the sticky-tail path is always taken.
        for _ in range(40):
            head = rng.choice("123456789") + "".join(rng.choice("0123456789") for _ in range(rng.randint(0, 19)))
            tail = "".join(rng.choice("0123456789") for _ in range(rng.randint(820, 900)))
            if tail[-1] == "0":
                tail = tail[:-1] + "7"
            exponent = rng.randint(-330, 0)
            text = f"{head}.{tail}e{exponent}"
            self.assertOracle(rng.choice(["", "-"]) + text)
        # Runs of nines that end exactly at (or run through) the 800-digit
        # cut-off, so that kept + 1 carries across many digits, followed by a
        # non-zero tail.
        for run in (1, 52, 400, 799):
            text = "1." + "9" * run + "0" * (829 - run) + "1e-5"
            self.assertOracle(text)
            self.assertOracle("-" + text)
        # The bug the sticky digit guards against: kept + 1 must never be
        # rounded as an exact value.  Take a midpoint M (between b and b+1,
        # with b odd, so the tie rounds up to b+1) and a literal just below M
        # whose 800-digit prefix is that of M minus one unit in the 800th
        # place, with a non-zero dropped tail.  Naively rounding the prefix up
        # would land exactly on the midpoint M and tie to b+1; round-to-nearest
        # of the true value is b.
        checked = 0
        while checked < 20:
            b = random_bits(rng, "normal") & ~SIGN_MASK
            if b >= _MAX_FINITE_BITS or b % 2 == 0:
                continue                    # need an odd lower neighbour
            midpoint = _midpoint_text(b)
            mantissa, _, exp_text = midpoint.partition("e")
            exponent = int(exp_text)
            z = max(0, 802 - len(mantissa)) + rng.randint(0, 40)
            # M - 10**(exponent - z): the first 800+ digits of the result are
            # one less than M's digits followed by nines, and the dropped tail
            # is all nines, so the literal always takes the >800-digit path.
            below = f"{big_str(big_int(mantissa) - 1)}{'9' * z}e{exponent - z}"
            self.assertEqual(bits(midpoint), b + 1, midpoint[:60])          # the tie itself rounds up (b + 1 is even)
            self.assertEqual(bits(below), b, below[:60])                    # strictly below the tie rounds down
            self.assertEqual(bits("-" + below), SIGN_MASK | b, below[:60])
            self.assertOracle(below)
            self.assertOracle("-" + below)
            checked += 1
        # Undershoot at 2.0: the midpoint between the largest float below 2
        # (2 - 2**-52, an odd pattern) and 2.0 itself is 2 - 2**-53.  The tie
        # goes to 2.0 (even mantissa); one decimal unit below it rounds to the
        # float below, 0x3fffffffffffffff; a non-zero tail far beyond the
        # midpoint's digits puts it strictly above the tie again.
        tie_below_two = exact_decimal_of_fraction(Fraction(2) - Fraction(1, 2 ** 53))
        self.assertEqual(bits(tie_below_two), 0x4000_0000_0000_0000)
        self.assertEqual(bits(perturb(tie_below_two, -1)), 0x3FFF_FFFF_FFFF_FFFF)
        self.assertEqual(bits("-" + perturb(tie_below_two, -1)), 0xBFFF_FFFF_FFFF_FFFF)
        self.assertEqual(bits(with_nonzero_tail(tie_below_two, 50)), 0x4000_0000_0000_0000)
        self.assertOracle(tie_below_two)
        self.assertOracle(perturb(tie_below_two, -1))
        self.assertOracle(with_nonzero_tail(tie_below_two, 50))

    def test_boundary_literals(self):
        # The exact stretch of decimal literals around each boundary, stepped
        # one unit in the last decimal place: the subnormal grid, the smallest
        # normal, the overflow threshold and the 2**53 integer boundary.
        # 2**-1075 is the tie with zero; its neighbours at the 324th decimal
        # place show the subnormal grid in action.
        zero_tie = Fraction(1, 2 ** 1075)
        base = exact_decimal_of_fraction(zero_tie)
        for delta in (-3, -2, -1, 0, 1, 2, 3, 4, 5):
            text = perturb(base, delta)
            self.assertOracle(text)
            self.assertOracle("-" + text)
        self.assertEqual(bits(base), 0)
        self.assertEqual(bits(perturb(base, -1)), 0)
        self.assertEqual(bits(perturb(base, 1)), 1)
        # The smallest normal 2**-1022, the float just below it, and the
        # midpoint between them.  The midpoint ties: its lower neighbour is an
        # odd subnormal, so ties-to-even rounds it up to the smallest normal,
        # and anything short of the midpoint rounds down to the largest
        # subnormal.
        smallest_normal = exact_decimal_of_fraction(Fraction(_SMALLEST_NORMAL, 2 ** 1074))
        self.assertEqual(bits(smallest_normal), 1 << 52)
        midpoint = Fraction(2 * _SMALLEST_NORMAL - 1, 2 ** 1075)
        midpoint_text = exact_decimal_of_fraction(midpoint)
        self.assertEqual(bits(midpoint_text), 1 << 52)
        self.assertEqual(bits("-" + midpoint_text), SIGN_MASK | (1 << 52))
        hair_below = exact_decimal_of_fraction(midpoint - Fraction(1, 2 ** 1080))
        self.assertEqual(bits(hair_below), (1 << 52) - 1)
        self.assertOracle(midpoint_text)
        self.assertOracle("-" + midpoint_text)
        self.assertOracle(hair_below)
        self.assertOracle("-" + hair_below)
        # The largest finite value, spelled exactly, and a nudge far too small
        # to move it.  The overflow threshold (2**54 - 1) * 2**970 is the
        # midpoint between the largest finite value and 2**1024; it ties to
        # even, i.e. to infinity, and one decimal unit either side does not.
        largest = exact_decimal_of_fraction(Fraction(_MAX_FINITE_SIGNIFICAND << 971))
        self.assertEqual(bits(largest), _MAX_FINITE_BITS)
        self.assertEqual(bits(perturb(largest, 1)), _MAX_FINITE_BITS)
        threshold = exact_decimal_of_fraction(Fraction(((1 << 54) - 1) << 970))
        self.assertEqual(bits(threshold), POS_INF)
        self.assertEqual(bits(perturb(threshold, -1)), _MAX_FINITE_BITS)
        self.assertEqual(bits("-" + threshold), SIGN_MASK | POS_INF)
        self.assertOracle(threshold)
        self.assertOracle(perturb(threshold, -1))
        self.assertOracle("-" + threshold)
        # 2**53 and the integers around it: only the even ones are representable.
        for value in range(2 ** 53 - 3, 2 ** 53 + 4):
            self.assertOracle(big_str(value))
            self.assertOracle("-" + big_str(value))
        self.assertEqual(bits(big_str(2 ** 53 + 1)), bits_of(2.0 ** 53))      # ties to even
        self.assertEqual(bits(big_str(2 ** 53 + 3)), bits_of(2.0 ** 53 + 4))  # ties to even

        literals = [
            # overshoot and undershoot next to each other
            "1.7976931348623157e308", "1.7976931348623158e308", "1.7976931348623159e308",
            "1.7976931348623155e308", "-1.7976931348623157e308", "-1.7976931348623158e308",
            "1.797693134862315807937289714053e308",
            "1.797693134862315807937289714054e308",
            "2.2250738585072011e-308", "2.2250738585072012e-308", "2.2250738585072013e-308", "2.2250738585072014e-308",
            "-2.2250738585072012e-308", "-2.2250738585072014e-308",
            "2.4703282292062327e-324", "2.4703282292062328e-324", "2.4703282292062327208828439643411068618252990130716238221279284125033775363510437593264991818081799618989828234772285886546332835517796989819938739800539093906315035659515570226392290858392449105184435931802849936536152500319370457678249219365623669863658480757001585769269903706311928279558551332927834338409351978015531246597263579574622766465272827220056374006485499977096599470454020828166226237857393450736339007967761930577506740176324673600968951340535537458516661134223766678604162159680461914467291840300530057530849048765391711386591646239524912623653881879636239373280423891018672348497668235089863388587925628302755995657524455507255189313690836254779186948667994968324049705821028513185451396213837722826145437693412532098591327667236328125e-324",
            "2.4703282292062327208828439643411068618252990130716238221279284125033775363510437593264991818081799618989828234772285886546332835517796989819938739800539093906315035659515570226392290858392449105184435931802849936536152500319370457678249219365623669863658480757001585769269903706311928279558551332927834338409351978015531246597263579574622766465272827220056374006485499977096599470454020828166226237857393450736339007967761930577506740176324673600968951340535537458516661134223766678604162159680461914467291840300530057530849048765391711386591646239524912623653881879636239373280423891018672348497668235089863388587925628302755995657524455507255189313690836254779186948667994968324049705821028513185451396213837722826145437693412532098591327667236328126e-324",
            # integers at the edges of exact representation
            "9007199254740992", "9007199254740993", "9007199254740994", "9007199254740995",
            "-9007199254740993", "18014398509481984", "18014398509481985", "18014398509481986",
            "0.5", "0.25", "0.1", "0.2", "0.3", "0", "-0", "+0.0", "0e999999999999999999999", "-0e-999999999999999999999",
            "1e-400", "-1e-400", "1e400", "-1e400",
            "4.9406564584124654e-324", "4.940656458412465441765687928682213723650598026143247644255856825006755072702087518652998363616359923797965646954457177309266567103559397963987747960107818781263007131903114045278458171678489821036887186360569987307230500063874091535649843873124733972731696151400317153853980741262385655911710266585566867681870395603106249319452715914924553293054565444011274801297099995419319894090804165633245247571478690147267801593552386115501348035264934720193790268107107491703332226844753335720832431936092382893458368060106011506169809753078342277318329247904982524730776375927247874656084778203734469699533647017972677717585125660551199131504891101451037862738167250955837389733598993664809941164205702637090279242767544565229087538682506419718265533447265625e-324",
            "2.225073858507201383090232717332404064219215980462331830553327416887204434813918195854283159012511020564067339731035811005152434161553460108856012385377718821130777993532002330479610147442583636071921565046942503734208375250806650616658158948720491179968591639648500635908770118304874799780887753749949451580451605050915399856582470818645113537935804992115981085766051992433352114352390148795699609591288891602992641511063466313393663477586513029371762047325631781485664350872122828637642044846811407613911477062801689853244110024161447421618567166150540154285084716752901903161322778896729707373123334086988983175067838846926092773977972858659654941091369095406136467568702398678315290680984617210924625396728515625e-308",
        ]
        for text in literals:
            with self.subTest(text=text[:40]):
                self.assertOracle(text)


class TestMidpointDigitBound(unittest.TestCase):
    """The 768-digit bound every binary64 rounding midpoint obeys."""

    def test_every_midpoint_fits_in_the_sticky_tail_budget(self):
        """Every binary64 rounding midpoint has at most 768 significant decimal digits.

        This is the bound the 800-digit sticky tail depends on (README, "Main
        decisions"): if a midpoint could need more than 800 significant digits,
        collapsing a longer literal's tail to "kept.1" could move it across that
        midpoint.  The test checks the bound three ways and pins the maximum.

        1. Structural.  The midpoint of finite patterns k and k + 1 is
           ``u * 2**p`` with u odd, 1 <= u <= 2**54 - 1, -1075 <= p <= 970.
           For p < 0 it equals ``u * 5**(-p) / 10**(-p)`` and u * 5**(-p) is
           odd, so its significant decimal digit count is the digit count of
           u * 5**(-p), which is monotone in u and in -p.  For p >= 0 it is
           u * 2**p, at most (2**54 - 1) * 2**970 < 10**309.  The largest odd
           u, 2**54 - 1, checked in every one of the 2,046 exponent classes
           (e2 = -1074 .. 971), therefore bounds every possible midpoint, and
           the largest count is found at e2 = -1074 (p = -1075).
        2. The maximum is achieved.  Three boundary midpoints reach 768 digits:
           the last subnormal pair, k = 2**52 - 2 (u = 2**53 - 3); the largest
           subnormal with the smallest normal, k = 2**52 - 1,
           ``(2**53 - 1) * 2**-1075``; and the last value below 2**-1021 with
           2**-1021 itself, k = 2**53 - 1, ``(2**54 - 1) * 2**-1075``.  Each
           exact midpoint literal must tie to even.
        3. Random.  20,000 random adjacent pairs across subnormals, small
           normals, normals and the whole finite range: none exceeds 768, and
           the exact midpoint literal ties to even every time.
        """
        # 1. Structural: the largest odd significand in every exponent class.
        largest_u = (1 << 54) - 1
        worst = 0
        for e2 in range(-1074, 972):
            p = e2 - 1
            n = largest_u << p if p >= 0 else largest_u * 5 ** (-p)
            count = len(big_str(n).rstrip("0"))
            self.assertLessEqual(count, _MIDPOINT_DIGIT_BOUND, f"e2={e2}")
            worst = max(worst, count)
        self.assertEqual(worst, _MIDPOINT_DIGIT_BOUND)

        # 2. The maximum is achieved.  k = 2**52 - 2: the last subnormal pair
        #    (u = 2**53 - 3); k = 2**52 - 1: the largest subnormal with the
        #    smallest normal (u = 2**53 - 1); k = 2**53 - 1: the last value
        #    below 2**-1021 with 2**-1021 itself (u = 2**54 - 1).  All three
        #    midpoints have 768 significant digits and tie to even.
        for k in ((1 << 52) - 2, (1 << 52) - 1, (1 << 53) - 1):
            text, count = _pair_midpoint_text(k)
            self.assertEqual(count, _MIDPOINT_DIGIT_BOUND, f"k={k:#x}")
            self.assertEqual(bits(text), k if k % 2 == 0 else k + 1, f"k={k:#x}")

        # 3. Random adjacent pairs, exact literal, ties-to-even.
        rng = random.Random(0x31C8A7)
        worst_random = 0
        for i in range(20000):
            kind = rng.randrange(4)
            if kind == 0:
                k = rng.randint(1, (1 << 52) - 1)                  # subnormal grid
            elif kind == 1:
                k = rng.randint(1 << 52, (1 << 53) - 1)            # 2**-1022 .. 2**-1021
            elif kind == 2:
                k = rng.randint(1 << 52, _MAX_FINITE_BITS - 1)     # any finite range
            else:
                while True:
                    k = rng.getrandbits(63)                        # unsigned finite pattern
                    if k < _MAX_FINITE_BITS:
                        break
            text, count = _pair_midpoint_text(k)
            self.assertLessEqual(count, _MIDPOINT_DIGIT_BOUND, f"case {i}: k={k:#x}")
            worst_random = max(worst_random, count)
            self.assertEqual(bits(text), k if k % 2 == 0 else k + 1, f"case {i}: k={k:#x}")
        self.assertEqual(worst_random, _MIDPOINT_DIGIT_BOUND)


if __name__ == "__main__":
    unittest.main()
