"""Tests for floatlens.decimal_parse: the strict grammar and exact rounding."""
from __future__ import annotations

import math
import random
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


if __name__ == "__main__":
    unittest.main()
