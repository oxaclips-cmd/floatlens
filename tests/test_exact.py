"""Tests for floatlens.exact: exact decimal expansion and full breakdown."""
from __future__ import annotations

import json
import math
import random
import unittest
from decimal import Decimal
from fractions import Fraction

from tests.support import big_int, big_str, bits_from_float, float_from_bits, random_bits

from floatlens import breakdown, decode_bits, exact_decimal, format_bits
from floatlens.bits import NotFiniteError, QNAN, SIGN_MASK
from floatlens.exact import dyadic_parts, exact_dyadic


def fraction_from_exact(text: str) -> Fraction:
    """Parse an exact decimal string (plain, no exponent) into a Fraction."""
    sign = -1 if text.startswith("-") else 1
    body = text.lstrip("+-")
    whole, _, frac = body.partition(".")
    digits = whole + frac
    return sign * Fraction(big_int(digits), 10 ** len(frac))


class TestDyadicParts(unittest.TestCase):
    def test_values(self):
        self.assertEqual(dyadic_parts(bits_from_float(1.0)), (0, 1 << 52, -52))
        self.assertEqual(dyadic_parts(bits_from_float(1.5)), (0, 3 << 51, -52))
        self.assertEqual(dyadic_parts(bits_from_float(0.0)), (0, 0, 0))
        self.assertEqual(dyadic_parts(bits_from_float(-0.0)), (1, 0, 0))
        self.assertEqual(dyadic_parts(1), (0, 1, -1074))  # smallest subnormal
        self.assertEqual(dyadic_parts(0x0010000000000000), (0, 1 << 52, -1074))  # smallest normal
        self.assertEqual(dyadic_parts(0x7FEFFFFFFFFFFFFF), (0, (1 << 53) - 1, 971))
        self.assertEqual(dyadic_parts(SIGN_MASK | 0x3FF0000000000000), (1, 1 << 52, -52))

    def test_reconstruction_matches_float(self):
        rng = random.Random(0xD7AD)
        for _ in range(2000):
            b = random_bits(rng, "finite")
            sign, m, e2 = dyadic_parts(b)
            value = Fraction(m) * Fraction(2) ** e2
            if sign:
                value = -value
            self.assertEqual(value, Fraction(float_from_bits(b)), f"{b:#018x}")

    def test_rejects_non_finite(self):
        for b in (0x7FF0000000000000, 0xFFF0000000000000, QNAN, 0x7FF0000000000001, 0xFFFFFFFFFFFFFFFF):
            with self.assertRaises(NotFiniteError):
                dyadic_parts(b)
            with self.assertRaises(ValueError):
                dyadic_parts(b)


class TestExactDyadic(unittest.TestCase):
    def test_small_cases(self):
        self.assertEqual(exact_dyadic(0, 0, 0), "0.0")
        self.assertEqual(exact_dyadic(1, 0, 0), "-0.0")
        self.assertEqual(exact_dyadic(0, 1, 0), "1.0")
        self.assertEqual(exact_dyadic(0, 3, 4), "48.0")
        self.assertEqual(exact_dyadic(0, 1, -1), "0.5")
        self.assertEqual(exact_dyadic(0, 1, -2), "0.25")
        self.assertEqual(exact_dyadic(0, 3, -2), "0.75")
        self.assertEqual(exact_dyadic(1, 5, -1), "-2.5")
        self.assertEqual(exact_dyadic(0, 2, -1), "1.0")

    def test_known_exact_expansions(self):
        self.assertEqual(
            exact_decimal(0.1),
            "0.1000000000000000055511151231257827021181583404541015625",
        )
        self.assertEqual(
            exact_decimal(0.3),
            "0.299999999999999988897769753748434595763683319091796875",
        )
        self.assertEqual(exact_decimal(0.5), "0.5")
        self.assertEqual(exact_decimal(-0.5), "-0.5")
        self.assertEqual(exact_decimal(1.0), "1.0")
        self.assertEqual(exact_decimal(-0.0), "-0.0")
        self.assertEqual(exact_decimal(0.0), "0.0")
        # 2**-1074 == 5**1074 * 10**-1074: 1074 decimal places, 751 significant digits.
        frac = exact_decimal(5e-324).split(".")[1]
        self.assertEqual(len(frac), 1074)
        self.assertEqual(frac.lstrip("0"), big_str(5 ** 1074))
        self.assertEqual(
            exact_decimal(1.7976931348623157e308),
            big_str((1 << 53) - 1 << 971) + ".0",
        )

    def test_matches_fraction_for_random_finite_values(self):
        rng = random.Random(0xE8AC7)
        for _ in range(300):
            b = random_bits(rng, "finite")
            text = exact_decimal(float_from_bits(b))
            self.assertEqual(fraction_from_exact(text), Fraction(float_from_bits(b)), f"{b:#018x}")
            # The exact expansion round-trips through our parser to the same bits.
            from floatlens import parse_bits

            self.assertEqual(parse_bits(text), b, text)

    def test_format_is_terminal_and_complete(self):
        """The exact string has no exponent, no trailing zeros, and a decimal point."""
        rng = random.Random(0xE8AC8)
        for _ in range(300):
            b = random_bits(rng, "finite")
            text = exact_decimal(float_from_bits(b))
            self.assertNotIn("e", text)
            self.assertNotIn("E", text)
            self.assertIn(".", text)
            self.assertFalse(text.endswith("."))
            frac = text.split(".")[1]
            if len(frac) > 1:
                self.assertFalse(frac.endswith("0"), text)
            # It agrees with Decimal's exact conversion for finite doubles.
            self.assertEqual(Decimal(text), Decimal(float_from_bits(b)), f"{b:#018x}")

    def test_digit_lengths(self):
        # 5e-324 needs 751 significant digits ("5" and 750 zeros before it): 2^-1074 = 5^1074 * 10^-1074.
        self.assertEqual(len(exact_decimal(5e-324).split(".")[1]), 1074)
        # The largest finite double is a 309-digit integer followed by ".0".
        text = exact_decimal(1.7976931348623157e308)
        self.assertEqual(len(text.split(".")[0]), 309)
        self.assertTrue(text.endswith(".0"))

    def test_rejects_non_finite(self):
        for x in (float("inf"), float("-inf"), float("nan")):
            with self.assertRaises(NotFiniteError):
                exact_decimal(x)

    def test_negative_values_have_leading_minus(self):
        self.assertTrue(exact_decimal(-1.0).startswith("-1.0"))
        self.assertTrue(exact_decimal(-5e-324).startswith("-0."))


class TestBreakdown(unittest.TestCase):
    def test_fields_for_0_point_1(self):
        d = breakdown(0.1)
        self.assertEqual(
            set(d),
            {
                "sign",
                "class",
                "biased_exponent",
                "exponent",
                "mantissa",
                "fraction_hex",
                "bits",
                "hex_float",
                "shortest",
                "exact",
            },
        )
        self.assertEqual(d["bits"], "0x3fb999999999999a")
        self.assertEqual(d["shortest"], "0.1")
        self.assertEqual(d["hex_float"], "0x1.999999999999ap-4")
        self.assertEqual(d["mantissa"], int("999999999999a", 16))
        self.assertEqual(d["biased_exponent"], 1019)
        self.assertEqual(d["exponent"], -4)
        self.assertEqual(
            d["exact"],
            "0.1000000000000000055511151231257827021181583404541015625",
        )

    def test_merge_with_decode_bits_and_shortest(self):
        rng = random.Random(0xB4EA4)
        for _ in range(500):
            b = random_bits(rng, "finite")
            x = float_from_bits(b)
            d = breakdown(x)
            dec = decode_bits(b)
            dec["shortest"] = format_bits(b)
            dec["exact"] = exact_decimal(x)
            self.assertEqual(d, dec)

    def test_inf_and_nan_have_no_exact_expansion(self):
        for x, expected_class, expected_shortest in (
            (float("inf"), "inf", "inf"),
            (float("-inf"), "inf", "-inf"),
            (float("nan"), "nan", "nan"),
        ):
            d = breakdown(x)
            self.assertEqual(d["class"], expected_class)
            self.assertIsNone(d["exact"])
            self.assertIsNone(d["exponent"])
            self.assertEqual(d["shortest"], expected_shortest)

    def test_json_serialisable(self):
        for x in (0.0, -0.0, 0.1, -5e-324, 1.7976931348623157e308, float("inf"), float("nan")):
            text = json.dumps(breakdown(x))
            self.assertIsInstance(text, str)

    def test_zero_breakdown(self):
        d = breakdown(-0.0)
        self.assertEqual(d["sign"], 1)
        self.assertEqual(d["class"], "zero")
        self.assertEqual(d["exact"], "-0.0")
        self.assertEqual(d["shortest"], "-0.0")
        self.assertEqual(d["hex_float"], "-0x0.0p+0")


if __name__ == "__main__":
    unittest.main()
