"""Tests for floatlens.dragon4: shortest round-trip formatting."""
from __future__ import annotations

import random
import unittest

from tests.support import float_from_bits, random_bits

from floatlens import format_bits, format_float, parse_bits, shortest_digits
from floatlens.bits import SIGN_MASK, QNAN, bits_of, float_of


def cpython_repr_bits(bits: int) -> str:
    return repr(float_from_bits(bits))


class TestSpecialValues(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(format_bits(0), "0.0")
        self.assertEqual(format_bits(SIGN_MASK), "-0.0")
        self.assertEqual(format_float(0.0), "0.0")
        self.assertEqual(format_float(-0.0), "-0.0")

    def test_infinities(self):
        self.assertEqual(format_bits(0x7FF0000000000000), "inf")
        self.assertEqual(format_bits(0xFFF0000000000000), "-inf")
        self.assertEqual(format_float(float("inf")), "inf")
        self.assertEqual(format_float(float("-inf")), "-inf")

    def test_nan_payload_and_sign_are_not_rendered(self):
        # Matches CPython repr: every NaN prints as "nan", regardless of sign or payload.
        self.assertEqual(format_bits(QNAN), "nan")
        self.assertEqual(format_bits(QNAN | SIGN_MASK), "nan")
        self.assertEqual(format_bits(0x7FF0000000000001), "nan")  # signalling
        self.assertEqual(format_bits(0x7FFFFFFFFFFFFFFF), "nan")
        self.assertEqual(format_bits(0xFFFFFFFFFFFFFFFF), "nan")


class TestKnownValues(unittest.TestCase):
    CASES = [
        ("1.0", "1.0"),
        ("-1.0", "-1.0"),
        ("0.1", "0.1"),
        ("0.2", "0.2"),
        ("0.3", "0.3"),
        ("0.1", "0.1"),
        ("1.5", "1.5"),
        ("100.0", "100.0"),
        ("1e15", "1000000000000000.0"),
        ("1e16", "1e+16"),
        ("1e-4", "0.0001"),
        ("1e-5", "1e-05"),
        ("1.5e-5", "1.5e-05"),
        ("1.5e300", "1.5e+300"),
        ("123456789.0", "123456789.0"),
        ("9007199254740992.0", "9007199254740992.0"),
        ("9007199254740994.0", "9007199254740994.0"),
        ("1234567890123456.0", "1234567890123456.0"),
        ("12345678901234567.0", "1.2345678901234568e+16"),
        ("0.0001234", "0.0001234"),
        ("0.00001234", "1.234e-05"),
    ]

    def test_known_decimal_renderings(self):
        for literal, expected in self.CASES:
            b = parse_bits(literal)
            self.assertEqual(format_bits(b), expected, literal)

    def test_notable_boundaries(self):
        cases = {
            "5e-324": "5e-324",
            "2.225073858507201e-308": "2.225073858507201e-308",
            "2.2250738585072014e-308": "2.2250738585072014e-308",
            "1.7976931348623157e+308": "1.7976931348623157e+308",
            "2.220446049250313e-16": "2.220446049250313e-16",
            "1.0000000000000002": "1.0000000000000002",
            "0.30000000000000004": "0.30000000000000004",
            "2.4703282292062328e-324": "5e-324",
        }
        for literal, expected in cases.items():
            self.assertEqual(format_float(float(literal)), expected, literal)

    def test_rounding_up_to_next_power_of_ten(self):
        # 9.999999999999999e22 is nearer 1e23 than any other binary64; the shortest
        # spelling is "1e+23" (one digit), checked in the selftest as well.
        self.assertEqual(format_float(float("9.999999999999999e22")), "1e+23")
        self.assertEqual(format_float(float("1e23")), "1e+23")
        # A carry out of the leading digit propagates through every digit; the value
        # just below 1e23 really is 9.999999999999997e+22 (0x44b52d02c7e14af5).
        self.assertEqual(format_float(float("9.999999999999998e22")), "9.999999999999997e+22")
        self.assertEqual(format_float(float("9.999999999999997e22")), "9.999999999999997e+22")
        self.assertEqual(format_float(float("9.999999999999996e22")), "9.999999999999996e+22")
        self.assertEqual(format_float(float("9999999999999998.0")), "9999999999999998.0")
        self.assertEqual(format_float(float("9999999999999999.0")), "1e+16")
        # 9.999999999999998e308 overflows to inf; the largest finite double is below.

    def test_exponent_always_has_at_least_two_digits(self):
        for literal in ("1e16", "1e-5", "1e100", "1e-100", "1e308", "1e-308"):
            text = format_float(float(literal))
            self.assertIn("e", text)
            mant, _, exp = text.partition("e")
            self.assertIn(exp[0], "+-")
            self.assertGreaterEqual(len(exp) - 1, 2)
            self.assertTrue(exp[1:].isdigit())

    def test_every_finite_value_ends_with_a_decimal_point_or_digit(self):
        rng = random.Random(1234)
        for _ in range(500):
            b = random_bits(rng, "finite")
            text = format_bits(b)
            self.assertTrue(text.replace("-", "").replace("+", "").replace("e", "").replace(".", "").isdigit(), text)


class TestNotationThresholds(unittest.TestCase):
    def test_threshold_below_ten_power_minus_four(self):
        # 1e-4 is fixed; 1e-5 is scientific.  The threshold is on the decimal exponent.
        self.assertEqual(format_float(1e-4), "0.0001")
        self.assertEqual(format_float(1e-5), "1e-05")
        self.assertEqual(format_float(9.999e-5), "9.999e-05")
        self.assertEqual(format_float(0.000123), "0.000123")
        self.assertEqual(format_float(0.0000123), "1.23e-05")

    def test_threshold_at_sixteen(self):
        self.assertEqual(format_float(1e15), "1000000000000000.0")
        self.assertEqual(format_float(1e16), "1e+16")
        self.assertEqual(format_float(9999999999999998.0), "9999999999999998.0")
        self.assertEqual(format_float(1e17), "1e+17")

    def test_integer_values_get_dot_zero(self):
        for literal in ("1", "2", "10", "1000000", "1e15"):
            self.assertTrue(format_float(float(literal)).endswith(".0"), literal)

    def test_fractional_fixed_values_do_not_get_trailing_zeros(self):
        self.assertEqual(format_float(0.5), "0.5")
        self.assertEqual(format_float(1.25), "1.25")
        self.assertEqual(format_float(100.5), "100.5")
        self.assertEqual(format_float(0.0001), "0.0001")
        self.assertEqual(format_float(123.0), "123.0")


class TestShortestProperty(unittest.TestCase):
    def test_random_round_trip_own_parser(self):
        rng = random.Random(0xF0A7)
        for kind in ("normal", "subnormal", "zero", "inf", "finite"):
            for _ in range(300):
                b = random_bits(rng, kind)
                text = format_bits(b)
                back = parse_bits(text)
                if (b & 0x7FF0000000000000) == 0x7FF0000000000000 and (b & 0xFFFFFFFFFFFFF):
                    # NaN renders as "nan"; only nan-ness is preserved.
                    self.assertTrue(back != back, text)
                elif (b & 0x7FF0000000000000) == 0x7FF0000000000000:
                    self.assertEqual(back, b & ~(0xFFFFFFFFFFFFF), text)
                else:
                    self.assertEqual(back, b, text)

    def test_random_matches_cpython_repr(self):
        rng = random.Random(0xF0A8)
        for i in range(5000):
            b = random_bits(rng, "normal")
            self.assertEqual(format_bits(b), cpython_repr_bits(b), f"case {i}: {b:#018x}")

    def test_subnormals_match_cpython_repr(self):
        rng = random.Random(0xF0A9)
        for i in range(1500):
            b = random_bits(rng, "subnormal")
            self.assertEqual(format_bits(b), cpython_repr_bits(b), f"case {i}: {b:#018x}")
        for b in (1, 2, 3, 4, 5, 0xFFFFF, 0xFFFFFFFFFFFFF, 0x1000000000000):
            self.assertEqual(format_bits(b), cpython_repr_bits(b), f"{b:#x}")

    def test_all_powers_of_two_round_trip_and_match(self):
        for biased in range(0, 0x7FF):
            for frac in (0, 1, 0xFFFFFFFFFFFFF):
                b = (biased << 52) | frac
                if biased == 0 and frac == 0:
                    continue
                self.assertEqual(format_bits(b), cpython_repr_bits(b), f"{b:#018x}")
                self.assertEqual(parse_bits(format_bits(b)), b, f"{b:#018x}")

    def test_every_digit_count_is_minimal(self):
        """The produced decimal has the fewest significant digits that round-trip.

        Checked against CPython's algorithm output (same shortest-decimal spec), and
        by an independent interval test built from the exact rounding interval.
        """
        from fractions import Fraction

        rng = random.Random(0xF0AA)
        for _ in range(300):
            # Positive values only: with negatives, nextafter(-inf) and nextafter(+inf)
            # swap roles, so the interval must be built around the ordered magnitude.
            b = random_bits(rng, "normal") & ~SIGN_MASK
            text = format_bits(b)
            digits, k = shortest_digits(b)
            # Matches the repr oracle exactly.
            self.assertEqual(text, cpython_repr_bits(b))
            # No trailing zero in the significant digits.
            self.assertTrue(len(digits) == 1 or digits[-1] != 0)
            # The decimal equals the shortest one: the interval [low, high] contains
            # no decimal with fewer significant digits.  Verify via the exact boundaries.
            x = Fraction(float_from_bits(b))
            import math

            below = math.nextafter(float_from_bits(b), -math.inf)
            above = math.nextafter(float_from_bits(b), math.inf)
            low = (Fraction(below) + x) / 2
            high = (x + Fraction(above)) / 2
            even = (b & 1) == 0
            if not even:
                low = low  # excluded endpoints
            value = Fraction(int("".join(map(str, digits)))) * (Fraction(10) ** (k - len(digits)))
            if even:
                self.assertTrue(low <= value <= high, text)
            else:
                self.assertTrue(low < value < high, text)
            # The neighbours on the (n-1)-digit grid lie a step of 10**(k-n+1) apart;
            # neither of them may fall inside the rounding interval of v.
            n = len(digits)
            step = Fraction(10) ** (k - n + 1)
            lower_neighbour = (value // step) * step
            if lower_neighbour == value:
                lower_neighbour -= step
            upper_neighbour = lower_neighbour + step
            in_interval = (lambda p: (low <= p <= high) if even else (low < p < high))
            self.assertFalse(in_interval(lower_neighbour), f"{text}: lower shorter {lower_neighbour}")
            self.assertFalse(in_interval(upper_neighbour), f"{text}: upper shorter {upper_neighbour}")

    def test_no_shorter_spelling_survives_a_truncation(self):
        # A weak but broad sanity property: truncating the produced digits to any
        # prefix either has fewer digits and fails the interval test or equals the value.
        rng = random.Random(0xF0AB)
        for _ in range(200):
            b = random_bits(rng, "normal")
            digits, k = shortest_digits(b)
            if len(digits) < 2:
                continue
            for cut in range(1, len(digits)):
                sign = "-" if b & SIGN_MASK else ""
                prefix = sign + "".join(map(str, digits[:cut])) + "e" + str(k - cut)
                self.assertNotEqual(parse_bits(prefix), b, f"{b:#x} {prefix} {digits} {k}")


class TestShortestDigitsApi(unittest.TestCase):
    def test_returns_digits_and_exponent(self):
        self.assertEqual(shortest_digits(bits_of(0.1)), ([1], 0))
        self.assertEqual(shortest_digits(bits_of(100.0)), ([1], 3))
        self.assertEqual(shortest_digits(bits_of(0.5)), ([5], 0))
        self.assertEqual(shortest_digits(bits_of(1.5)), ([1, 5], 1))
        self.assertEqual(shortest_digits(bits_of(1234.5)), ([1, 2, 3, 4, 5], 4))
        self.assertEqual(shortest_digits(bits_of(5e-324)), ([5], -323))
        self.assertEqual(shortest_digits(0x7FEFFFFFFFFFFFFF), ([1, 7, 9, 7, 6, 9, 3, 1, 3, 4, 8, 6, 2, 3, 1, 5, 7], 309))

    def test_rejects_non_finite_and_zero(self):
        for b in (0, SIGN_MASK, 0x7FF0000000000000, 0xFFF0000000000000, QNAN, 0x7FF0000000000001):
            with self.assertRaises(ValueError):
                shortest_digits(b)

    def test_format_float_equals_format_bits(self):
        rng = random.Random(0xF0AC)
        for _ in range(300):
            b = random_bits(rng, "finite")
            self.assertEqual(format_float(float_of(b)), format_bits(b))

    def test_masks_nothing_but_accepts_any_int(self):
        # format_bits of a normal pattern is stable regardless of caller passing ints.
        b = bits_of(3.141592653589793)
        self.assertEqual(format_bits(b), "3.141592653589793")
        self.assertEqual(format_float(3.141592653589793), "3.141592653589793")


if __name__ == "__main__":
    unittest.main()
