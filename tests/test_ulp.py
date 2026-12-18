"""Tests for floatlens.ulp: neighbours, ULP and ULP distance."""
from __future__ import annotations

import math
import random
import unittest

from tests.support import bits_from_float, float_from_bits, random_bits

from floatlens import bits_of, next_float, prev_float, ulp, ulp_distance
from floatlens.bits import NotFiniteError, QNAN, SIGN_MASK

MIN_SUBNORMAL = 5e-324
MAX_FINITE = 1.7976931348623157e308
MIN_NORMAL = 2.2250738585072014e-308
POS_INF = float("inf")
NEG_INF = float("-inf")


class TestNextPrev(unittest.TestCase):
    def test_known_steps(self):
        self.assertEqual(next_float(1.0), 1.0000000000000002)
        self.assertEqual(prev_float(1.0), 0.9999999999999999)
        self.assertEqual(next_float(0.0), MIN_SUBNORMAL)
        self.assertEqual(prev_float(0.0), -MIN_SUBNORMAL)
        self.assertEqual(next_float(-0.0), MIN_SUBNORMAL)
        self.assertEqual(prev_float(-0.0), -MIN_SUBNORMAL)
        self.assertEqual(prev_float(MIN_SUBNORMAL), 0.0)
        self.assertEqual(bits_of(prev_float(MIN_SUBNORMAL)), 0)  # +0.0, not -0.0
        self.assertEqual(next_float(-MIN_SUBNORMAL), 0.0)
        self.assertEqual(bits_of(next_float(-MIN_SUBNORMAL)), 0)  # +0.0
        self.assertEqual(prev_float(-MIN_SUBNORMAL), -1e-323)
        self.assertEqual(next_float(MAX_FINITE), POS_INF)
        self.assertEqual(prev_float(-MAX_FINITE), NEG_INF)
        self.assertEqual(next_float(-MAX_FINITE), -1.7976931348623155e308)
        self.assertEqual(prev_float(MIN_NORMAL), 2.225073858507201e-308)
        self.assertEqual(next_float(0.9999999999999999), 1.0)  # crosses binade boundary
        self.assertEqual(prev_float(2.0), 1.9999999999999998)

    def test_infinities_saturate(self):
        self.assertEqual(next_float(POS_INF), POS_INF)
        self.assertEqual(prev_float(NEG_INF), NEG_INF)
        self.assertEqual(prev_float(POS_INF), MAX_FINITE)
        self.assertEqual(next_float(NEG_INF), -MAX_FINITE)

    def test_nan_raises(self):
        for nan_bits in (QNAN, SIGN_MASK | QNAN, 0x7FF0000000000001, 0xFFFFFFFFFFFFFFFF):
            x = float_from_bits(nan_bits)
            with self.assertRaises(NotFiniteError):
                next_float(x)
            with self.assertRaises(NotFiniteError):
                prev_float(x)

    def test_matches_math_nextafter_on_random_values(self):
        rng = random.Random(0x4E47)
        for _ in range(3000):
            b = random_bits(rng, "all")
            x = float_from_bits(b)
            if math.isnan(x):
                continue
            self.assertEqual(bits_of(next_float(x)), bits_of(math.nextafter(x, math.inf)), f"{b:#018x}")
            self.assertEqual(bits_of(prev_float(x)), bits_of(math.nextafter(x, -math.inf)), f"{b:#018x}")

    def test_next_then_prev_is_identity(self):
        rng = random.Random(0x4E48)
        for _ in range(2000):
            b = random_bits(rng, "all")
            x = float_from_bits(b)
            if math.isnan(x):
                continue
            self.assertEqual(bits_of(prev_float(next_float(x))), b & 0xFFFFFFFFFFFFFFFF, f"{b:#018x}")
            self.assertEqual(bits_of(next_float(prev_float(x))), b & 0xFFFFFFFFFFFFFFFF, f"{b:#018x}")

    def test_next_float_is_greater_than_finite_input(self):
        rng = random.Random(0x4E49)
        for _ in range(1000):
            b = random_bits(rng, "finite")
            x = float_from_bits(b)
            y = next_float(x)
            self.assertGreater(y, x)
            self.assertGreater(x, prev_float(x))


class TestUlp(unittest.TestCase):
    def test_known_values(self):
        self.assertEqual(ulp(0.0), MIN_SUBNORMAL)
        self.assertEqual(ulp(-0.0), MIN_SUBNORMAL)
        self.assertEqual(ulp(MIN_SUBNORMAL), MIN_SUBNORMAL)
        self.assertEqual(ulp(MIN_NORMAL), MIN_SUBNORMAL)
        self.assertEqual(ulp(1.0), 2.0 ** -52)
        self.assertEqual(ulp(-1.0), 2.0 ** -52)
        self.assertEqual(ulp(2.0), 2.0 ** -51)
        self.assertEqual(ulp(0.5), 2.0 ** -53)
        self.assertEqual(ulp(1.5), 2.0 ** -52)
        self.assertEqual(ulp(MAX_FINITE), 2.0 ** 971)
        self.assertEqual(ulp(2.225073858507201e-308), MIN_SUBNORMAL)

    def test_matches_math_ulp_on_random_values(self):
        rng = random.Random(0x01B)
        for _ in range(3000):
            b = random_bits(rng, "all")
            x = float_from_bits(b)
            if math.isnan(x) or math.isinf(x):
                continue
            self.assertEqual(bits_of(ulp(x)), bits_of(math.ulp(x)), f"{b:#018x}")

    def test_ulp_of_normal_is_gap_to_next(self):
        """For a positive normal value in [2**k, 2**(k+1)), ulp == next - x exactly."""
        rng = random.Random(0x01C)
        for _ in range(500):
            b = random_bits(rng, "normal") & ~SIGN_MASK
            x = float_from_bits(b)
            # At a power of two boundary the gap below is half the gap above; math.ulp
            # returns the upper gap, which is also what ulp() returns.
            self.assertEqual(ulp(x), next_float(x) - x, f"{b:#018x}")
            self.assertEqual(ulp(x), x - prev_float(x) if x != 2.0 ** math.floor(math.log2(x)) else ulp(x), f"{b:#018x}")

    def test_ulp_relates_to_math_ulp_at_powers_of_two(self):
        for k in range(-1022, 1024):
            x = math.ldexp(1.0, k)
            self.assertEqual(ulp(x), math.ldexp(1.0, k - 52) if k > -1022 else MIN_SUBNORMAL)
            self.assertEqual(ulp(x), math.ulp(x))

    def test_non_finite_raises(self):
        for x in (POS_INF, NEG_INF, float("nan")):
            with self.assertRaises(NotFiniteError):
                ulp(x)


class TestUlpDistance(unittest.TestCase):
    def test_known_distances(self):
        self.assertEqual(ulp_distance(1.0, 1.0000000000000002), 1)
        self.assertEqual(ulp_distance(1.0000000000000002, 1.0), -1)
        self.assertEqual(ulp_distance(1.0, 1.0), 0)
        self.assertEqual(ulp_distance(0.0, -0.0), 0)
        self.assertEqual(ulp_distance(-0.0, 0.5), 0x3FE0000000000000)
        self.assertEqual(ulp_distance(0.5, -0.0), -0x3FE0000000000000)
        self.assertEqual(ulp_distance(-MIN_SUBNORMAL, MIN_SUBNORMAL), 2)
        self.assertEqual(ulp_distance(MIN_SUBNORMAL, 0.0), -1)
        self.assertEqual(ulp_distance(MAX_FINITE, POS_INF), 1)
        self.assertEqual(ulp_distance(-MAX_FINITE, NEG_INF), -1)
        # indices -0x7ff0000000000000 .. +0x7ff0000000000000
        self.assertEqual(ulp_distance(NEG_INF, POS_INF), 2 * 0x7FF0000000000000)
        self.assertEqual(ulp_distance(1.0, 2.0), 1 << 52)
        self.assertEqual(ulp_distance(0.0, 1.0), 0x3FF0000000000000)

    def test_nan_raises(self):
        with self.assertRaises(NotFiniteError):
            ulp_distance(float("nan"), 1.0)
        with self.assertRaises(NotFiniteError):
            ulp_distance(1.0, float("nan"))
        with self.assertRaises(NotFiniteError):
            ulp_distance(float("nan"), float("nan"))

    def test_infinities_are_ordered_sentinels(self):
        self.assertEqual(ulp_distance(NEG_INF, NEG_INF), 0)
        self.assertEqual(ulp_distance(POS_INF, POS_INF), 0)
        self.assertEqual(ulp_distance(POS_INF, MAX_FINITE), -1)
        self.assertEqual(ulp_distance(NEG_INF, -MAX_FINITE), 1)

    def test_antisymmetry_and_additivity(self):
        rng = random.Random(0x01D)
        vals = [float_from_bits(random_bits(rng, "finite")) for _ in range(300)]
        a, b, c = vals[0], vals[1], vals[2]
        self.assertEqual(ulp_distance(a, b), -ulp_distance(b, a))
        self.assertEqual(ulp_distance(a, b) + ulp_distance(b, c), ulp_distance(a, c))
        self.assertEqual(ulp_distance(b, a) + ulp_distance(c, b), ulp_distance(c, a))

    def test_equals_step_count_for_small_distances(self):
        rng = random.Random(0x01E)
        for _ in range(200):
            x = float_from_bits(random_bits(rng, "finite"))
            steps = rng.randint(0, 40)
            y = x
            for _ in range(steps):
                y = next_float(y)
            self.assertEqual(ulp_distance(x, y), steps)
            z = x
            for _ in range(steps):
                z = prev_float(z)
            self.assertEqual(ulp_distance(x, z), -steps)

    def test_matches_ordered_rank_difference(self):
        rng = random.Random(0x01F)
        for _ in range(1000):
            a = float_from_bits(random_bits(rng, "all" if rng.random() < 0.2 else "finite"))
            b = float_from_bits(random_bits(rng, "all" if rng.random() < 0.2 else "finite"))
            if math.isnan(a) or math.isnan(b):
                continue
            d = ulp_distance(a, b)
            if a < b:
                self.assertGreater(d, 0)
            elif a > b:
                self.assertLess(d, 0)
            else:
                self.assertEqual(d, 0)

    def test_distance_matches_exact_values(self):
        # 1.0 and its successor differ by exactly 2**-52.
        a, b = 1.0, next_float(1.0)
        self.assertEqual(ulp_distance(a, b), 1)
        self.assertEqual(b - a, 2.0 ** -52)


if __name__ == "__main__":
    unittest.main()
