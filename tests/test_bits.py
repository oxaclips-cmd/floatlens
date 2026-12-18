"""Tests for floatlens.bits: bit patterns, classification, decode, hex float."""
from __future__ import annotations

import math
import random
import struct
import unittest

from tests.support import float_from_bits, random_bits

from floatlens import bits_of, classify_bits, decode_bits, float_of, hex_float
from floatlens.bits import (
    ALL_BITS,
    EXP_MASK,
    MANT_MASK,
    POS_INF,
    QNAN,
    SIGN_MASK,
    is_finite_bits,
    is_nan_bits,
    is_zero_bits,
)

MAX_FINITE = 0x7FEFFFFFFFFFFFFF
MIN_NORMAL = 0x0010000000000000
MIN_SUBNORMAL = 0x0000000000000001
NEG_INF = SIGN_MASK | POS_INF


class TestBitsOfFloatOf(unittest.TestCase):
    def test_roundtrip_for_every_random_pattern(self):
        rng = random.Random(0xB175)
        for _ in range(2000):
            b = rng.getrandbits(64)
            self.assertEqual(bits_of(float_of(b)), b)

    def test_known_patterns(self):
        self.assertEqual(bits_of(0.0), 0)
        self.assertEqual(bits_of(-0.0), SIGN_MASK)
        self.assertEqual(bits_of(1.0), 0x3FF0000000000000)
        self.assertEqual(bits_of(-1.0), 0xBFF0000000000000)
        self.assertEqual(bits_of(0.1), 0x3FB999999999999A)
        self.assertEqual(bits_of(float("inf")), POS_INF)
        self.assertEqual(bits_of(float("-inf")), NEG_INF)
        self.assertEqual(bits_of(5e-324), MIN_SUBNORMAL)
        self.assertEqual(bits_of(1.7976931348623157e308), MAX_FINITE)

    def test_float_of_known_patterns(self):
        self.assertEqual(float_of(0), 0.0)
        self.assertEqual(math.copysign(1.0, float_of(SIGN_MASK)), -1.0)
        self.assertEqual(float_of(0x3FF0000000000000), 1.0)
        self.assertEqual(float_of(POS_INF), float("inf"))
        self.assertEqual(float_of(NEG_INF), float("-inf"))
        self.assertTrue(math.isnan(float_of(QNAN)))
        self.assertEqual(float_of(MIN_SUBNORMAL), 5e-324)
        self.assertEqual(float_of(MAX_FINITE), 1.7976931348623157e308)

    def test_float_of_masks_to_64_bits(self):
        b = bits_of(3.141592653589793)
        self.assertEqual(bits_of(float_of(b | (1 << 64))), b)
        self.assertEqual(bits_of(float_of(b + (0x1234 << 64))), b)

    def test_float_of_negative_input_wraps_like_unsigned(self):
        # float_of masks with ALL_BITS, so -1 becomes 0xFFFF... (a quiet NaN with sign).
        self.assertEqual(float_of(-1) != float_of(-1), True)
        self.assertEqual(bits_of(float_of(-1)), ALL_BITS)


class TestClassification(unittest.TestCase):
    def test_class_names(self):
        self.assertEqual(classify_bits(0), "zero")
        self.assertEqual(classify_bits(SIGN_MASK), "zero")
        self.assertEqual(classify_bits(MIN_SUBNORMAL), "subnormal")
        self.assertEqual(classify_bits(SIGN_MASK | MIN_SUBNORMAL), "subnormal")
        self.assertEqual(classify_bits(0x000FFFFFFFFFFFFF), "subnormal")
        self.assertEqual(classify_bits(MIN_NORMAL), "normal")
        self.assertEqual(classify_bits(SIGN_MASK | MIN_NORMAL), "normal")
        self.assertEqual(classify_bits(MAX_FINITE), "normal")
        self.assertEqual(classify_bits(POS_INF), "inf")
        self.assertEqual(classify_bits(NEG_INF), "inf")
        self.assertEqual(classify_bits(QNAN), "nan")
        self.assertEqual(classify_bits(0xFFF8000000000000), "nan")
        self.assertEqual(classify_bits(0x7FF0000000000001), "nan")  # signalling
        self.assertEqual(classify_bits(0xFFFFFFFFFFFFFFFF), "nan")

    def test_classify_matches_cpython(self):
        rng = random.Random(0xC1A55)
        for _ in range(3000):
            b = rng.getrandbits(64)
            x = float_from_bits(b)
            if math.isnan(x):
                expected = "nan"
            elif math.isinf(x):
                expected = "inf"
            elif x == 0.0:
                expected = "zero"
            elif abs(x) < 2.2250738585072014e-308:
                expected = "subnormal"
            else:
                expected = "normal"
            self.assertEqual(classify_bits(b), expected, f"{b:#018x}")

    def test_predicates(self):
        for b in (0, SIGN_MASK, MIN_SUBNORMAL, MIN_NORMAL, MAX_FINITE, SIGN_MASK | MAX_FINITE):
            self.assertTrue(is_finite_bits(b))
            self.assertFalse(is_nan_bits(b))
        for b in (POS_INF, NEG_INF, QNAN, 0x7FF0000000000001, 0xFFF0000000000001):
            self.assertFalse(is_finite_bits(b))
        for b in (QNAN, 0x7FF0000000000001, 0xFFF0000000000001, 0xFFF8000000000000, ALL_BITS):
            self.assertTrue(is_nan_bits(b))
        for b in (POS_INF, NEG_INF):
            self.assertFalse(is_nan_bits(b))
        for b in (0, SIGN_MASK):
            self.assertTrue(is_zero_bits(b))
        for b in (MIN_SUBNORMAL, MIN_NORMAL, POS_INF, QNAN):
            self.assertFalse(is_zero_bits(b))
        self.assertFalse(is_zero_bits(SIGN_MASK | MIN_SUBNORMAL))

    def test_classify_masks_high_bits_like_decode(self):
        b = bits_of(0.1)
        self.assertEqual(classify_bits(b | (1 << 70)), "normal")
        self.assertEqual(classify_bits((1 << 70) | SIGN_MASK), "zero")


class TestDecode(unittest.TestCase):
    def test_decode_normal(self):
        d = decode_bits(bits_of(1.0))
        self.assertEqual(
            d,
            {
                "sign": 0,
                "class": "normal",
                "biased_exponent": 1023,
                "exponent": 0,
                "mantissa": 0,
                "fraction_hex": "0x0000000000000",
                "bits": "0x3ff0000000000000",
                "hex_float": "0x1.0000000000000p+0",
            },
        )

    def test_decode_negative_normal(self):
        d = decode_bits(bits_of(-0.1))
        self.assertEqual(d["sign"], 1)
        self.assertEqual(d["biased_exponent"], 1019)
        self.assertEqual(d["exponent"], -4)
        self.assertEqual(d["mantissa"], 0x999999999999A)
        self.assertEqual(d["fraction_hex"], "0x999999999999a")
        self.assertEqual(d["bits"], "0xbfb999999999999a")
        self.assertEqual(d["hex_float"], "-0x1.999999999999ap-4")

    def test_decode_subnormal(self):
        d = decode_bits(MIN_SUBNORMAL)
        self.assertEqual(d["sign"], 0)
        self.assertEqual(d["class"], "subnormal")
        self.assertEqual(d["biased_exponent"], 0)
        self.assertEqual(d["exponent"], -1022)
        self.assertEqual(d["mantissa"], 1)
        self.assertEqual(d["fraction_hex"], "0x0000000000001")
        self.assertEqual(d["bits"], "0x0000000000000001")
        self.assertEqual(d["hex_float"], "0x0.0000000000001p-1022")

    def test_decode_zero(self):
        d = decode_bits(SIGN_MASK)
        self.assertEqual(d["sign"], 1)
        self.assertEqual(d["class"], "zero")
        self.assertEqual(d["biased_exponent"], 0)
        self.assertIsNone(d["exponent"])
        self.assertEqual(d["mantissa"], 0)
        self.assertEqual(d["hex_float"], "-0x0.0p+0")

    def test_decode_inf_and_nan(self):
        d = decode_bits(POS_INF)
        self.assertEqual(d["class"], "inf")
        self.assertIsNone(d["exponent"])
        self.assertEqual(d["biased_exponent"], 0x7FF)
        self.assertEqual(d["mantissa"], 0)
        self.assertEqual(d["hex_float"], "inf")

        d = decode_bits(NEG_INF)
        self.assertEqual(d["sign"], 1)
        self.assertEqual(d["hex_float"], "-inf")

        d = decode_bits(QNAN)
        self.assertEqual(d["class"], "nan")
        self.assertIsNone(d["exponent"])
        self.assertEqual(d["mantissa"], 1 << 51)
        self.assertEqual(d["hex_float"], "nan")

        d = decode_bits(0xFFF0000000000001)
        self.assertEqual(d["sign"], 1)
        self.assertEqual(d["class"], "nan")
        self.assertEqual(d["hex_float"], "-nan")

    def test_decode_hex_float_consistency(self):
        rng = random.Random(0xDEC0DE)
        for _ in range(1000):
            b = rng.getrandbits(64)
            d = decode_bits(b)
            self.assertEqual(d["bits"], f"0x{b:016x}")
            self.assertEqual(d["sign"], b >> 63)
            self.assertEqual(d["biased_exponent"], (b & EXP_MASK) >> 52)
            self.assertEqual(d["mantissa"], b & MANT_MASK)
            self.assertEqual(d["fraction_hex"], f"0x{b & MANT_MASK:013x}")
            self.assertEqual(d["class"], classify_bits(b))


class TestHexFloat(unittest.TestCase):
    def test_matches_cpython_float_hex_for_finite_values(self):
        rng = random.Random(0x4E46)
        for _ in range(3000):
            b = random_bits(rng, "finite")
            self.assertEqual(hex_float(b), float.hex(float_from_bits(b)), f"{b:#018x}")

    def test_special_values(self):
        self.assertEqual(hex_float(0), "0x0.0p+0")
        self.assertEqual(hex_float(SIGN_MASK), "-0x0.0p+0")
        self.assertEqual(hex_float(POS_INF), "inf")
        self.assertEqual(hex_float(NEG_INF), "-inf")
        self.assertEqual(hex_float(QNAN), "nan")
        self.assertEqual(hex_float(NEG_INF | 1), "-nan")
        # Any NaN prints just its sign and "nan", never a payload.
        self.assertEqual(hex_float(0x7FF0000000000001), "nan")
        self.assertEqual(hex_float(0x7FFFFFFFFFFFFFFF), "nan")

    def test_known_spellings(self):
        self.assertEqual(hex_float(bits_of(1.0)), "0x1.0000000000000p+0")
        self.assertEqual(hex_float(bits_of(0.5)), "0x1.0000000000000p-1")
        self.assertEqual(hex_float(bits_of(2.0)), "0x1.0000000000000p+1")
        self.assertEqual(hex_float(bits_of(0.1)), "0x1.999999999999ap-4")
        self.assertEqual(hex_float(MIN_SUBNORMAL), "0x0.0000000000001p-1022")
        self.assertEqual(hex_float(MIN_NORMAL), "0x1.0000000000000p-1022")
        self.assertEqual(hex_float(MAX_FINITE), "0x1.fffffffffffffp+1023")

    def test_round_trips_through_cpython_fromhex(self):
        rng = random.Random(0x4E47)
        for _ in range(500):
            b = random_bits(rng, "finite")
            text = hex_float(b)
            self.assertEqual(bits_of(float.fromhex(text)), b, text)

    def test_exponent_has_explicit_sign(self):
        for b in (bits_of(1.0), bits_of(0.5), MIN_SUBNORMAL, MAX_FINITE):
            text = hex_float(b)
            p = text.rindex("p")
            self.assertIn(text[p + 1], "+-")
            self.assertTrue(text[p + 2 :].isdigit())
        # Subnormals keep the fixed -1022 exponent rather than normalising.
        self.assertEqual(hex_float(0x0008000000000000), "0x0.8000000000000p-1022")

    def test_masks_high_bits(self):
        b = bits_of(1.5)
        self.assertEqual(hex_float(b | (1 << 64)), hex_float(b))


class TestConstants(unittest.TestCase):
    def test_masks_partition_the_word(self):
        self.assertEqual(SIGN_MASK | EXP_MASK | MANT_MASK, ALL_BITS)
        self.assertEqual(SIGN_MASK & EXP_MASK, 0)
        self.assertEqual(EXP_MASK & MANT_MASK, 0)
        self.assertEqual(ALL_BITS.bit_length(), 64)

    def test_struct_agreement(self):
        b = bits_of(2.5)
        self.assertEqual(b, struct.unpack(">Q", struct.pack(">d", 2.5))[0])


if __name__ == "__main__":
    unittest.main()
