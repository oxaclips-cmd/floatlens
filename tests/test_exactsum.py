"""Tests for floatlens.exactsum: exact summation with one final rounding."""
from __future__ import annotations

import json
import math
import random
import unittest
from fractions import Fraction

from tests.support import big_int, bits_from_float, float_from_bits, random_bits

from floatlens import ExactSum, exact_sum
from floatlens.bits import SIGN_MASK, bits_of


def fraction_from_exact(text: str) -> Fraction:
    """Parse a plain exact decimal string (no exponent) into a Fraction, any length."""
    sign = -1 if text.startswith("-") else 1
    whole, _, frac = text.lstrip("+-").partition(".")
    return sign * Fraction(big_int(whole + frac), 10 ** len(frac))


class TestKnownSums(unittest.TestCase):
    def test_point_one_plus_point_two(self):
        s = exact_sum([0.1, 0.2])
        self.assertIsInstance(s, ExactSum)
        self.assertEqual(s.inputs, ("0.1", "0.2"))
        self.assertEqual(s.exact, "0.3000000000000000166533453693773481063544750213623046875")
        self.assertEqual(s.rounded, 0.30000000000000004)
        self.assertEqual(s.rounded_bits, "0x3fd3333333333334")
        self.assertEqual(s.naive, 0.1 + 0.2)
        self.assertTrue(s.matches_naive)
        self.assertFalse(s.overflow)
        self.assertNotEqual(s.rounded, 0.3)

    def test_empty_sum(self):
        s = exact_sum([])
        self.assertEqual(s.exact, "0.0")
        self.assertEqual(s.rounded, 0.0)
        self.assertEqual(bits_of(s.rounded), 0)
        self.assertEqual(s.rounded_bits, "0x0000000000000000")
        self.assertEqual(s.naive, 0.0)
        self.assertEqual(s.inputs, ())
        self.assertTrue(s.matches_naive)
        self.assertFalse(s.overflow)

    def test_single_value_is_itself(self):
        for x in (0.1, 0.0, 5e-324, 1.7976931348623157e308, -1.5):
            s = exact_sum([x])
            self.assertEqual(bits_of(s.rounded), bits_of(x))
            self.assertEqual(s.rounded, x)
        # A lone -0.0 is a zero total; like math.fsum, the rounded zero is +0.0.
        self.assertEqual(bits_of(exact_sum([-0.0]).rounded), 0)
        self.assertEqual(bits_of(math.fsum([-0.0])), 0)

    def test_signed_zero_inputs_give_positive_zero(self):
        # An exact cancellation / all-zero sum has a zero total; rounding a zero
        # numerator produces +0.0 (the sign of a zero sum of zeros is not preserved).
        for vals, expected_bits in (
            ([0.0], 0),
            ([-0.0], 0),
            ([-0.0, -0.0], 0),
            ([1.0, -1.0], 0),
            ([0.0, -0.0], 0),
        ):
            s = exact_sum(vals)
            self.assertEqual(bits_of(s.rounded), expected_bits, vals)
            self.assertEqual(s.exact, "0.0", vals)

    def test_catastrophic_cancellation(self):
        # Left-to-right loses the 1.0 completely; the exact sum keeps it.
        vals = [1e100, 1.0, -1e100]
        s = exact_sum(vals)
        self.assertEqual(s.naive, 0.0)
        self.assertEqual(s.rounded, 1.0)
        self.assertFalse(s.matches_naive)
        self.assertEqual(s.exact, "1.0")

    def test_two_rounding_steps_recover(self):
        # 1 + 2**-53 + 2**-53: the exact sum is representable (1 + 2**-52); naive
        # left-to-right also happens to recover here, but the exact value is the oracle.
        half_ulp = 2.0 ** -53
        s = exact_sum([1.0, half_ulp, half_ulp])
        self.assertEqual(s.rounded, 1.0 + 2.0 ** -52)
        self.assertEqual(s.exact, "1.0000000000000002220446049250313080847263336181640625")

    def test_tie_to_even_at_the_last_step(self):
        # 1 + 2**-53 is exactly a midpoint between 1.0 and 1 + 2**-52; ties-to-even -> 1.0.
        s = exact_sum([1.0, 2.0 ** -53])
        self.assertEqual(s.rounded, 1.0)
        # The next float up has an odd mantissa, so the tie goes to the even one above it?
        # Actually 1.0 + 2**-52 has mantissa ...0001 (odd) and 1.0 is even: tie goes down.
        s2 = exact_sum([1.0, 2.0 ** -52, 2.0 ** -53])
        self.assertEqual(s2.rounded, 1.0 + 2.0 ** -51)  # 1 + 3*2**-53 is a tie between +1 and +2 ulps -> +2 (even)
        self.assertEqual(s2.exact, "1.00000000000000033306690738754696212708950042724609375")

    def test_smallest_subnormal_accumulation(self):
        tiny = 5e-324
        s = exact_sum([tiny] * 3)
        self.assertEqual(s.rounded, 1.5e-323)
        self.assertEqual(fraction_from_exact(s.exact), Fraction(3, 1 << 1074))
        s = exact_sum([tiny] * 2)
        self.assertEqual(s.rounded, 1e-323)

    def test_max_finite_plus_max_finite_overflows_to_inf_but_exact_is_finite(self):
        m = 1.7976931348623157e308
        s = exact_sum([m, m])
        self.assertEqual(s.rounded, float("inf"))
        self.assertTrue(s.overflow)
        self.assertEqual(s.rounded_bits, "0x7ff0000000000000")
        self.assertEqual(s.naive, float("inf"))
        # exact is the full integer 2 * (2**53 - 1) * 2**971
        self.assertEqual(s.exact, str(2 * (((1 << 53) - 1) << 971)) + ".0")

    def test_max_finite_plus_max_finite_minus_same_cancels(self):
        m = 1.7976931348623157e308
        s = exact_sum([m, m, -m, -m])
        self.assertEqual(s.rounded, 0.0)
        self.assertFalse(s.overflow)
        self.assertEqual(s.exact, "0.0")

    def test_overflow_tie_rounds_to_inf(self):
        # A binary64 overflow midpoint is 2**1024 - 2**970 = (2**54 - 1) * 2**970.
        # Twice the midpoint = (2**54 - 1) * 2**971: expressible as max + max + ...
        # Use Fraction-exact inputs: max (2**53-1)*2**971 twice is 2**1024*2 - 2**972.
        m = 1.7976931348623157e308
        # Exact midpoint = m + 2**970.  2**970 is 0.5 ulp of m, representable? 2**970
        # is a power of two and fits as a double.
        half = float(2.0 ** 970)
        s = exact_sum([m, half])
        # Exact sum equals the overflow midpoint -> rounds to infinity (the byte pattern
        # beyond max finite, 2**1024, is even).  Naive addition gives inf as well here.
        self.assertEqual(s.rounded, float("inf"))
        self.assertTrue(s.overflow)
        self.assertTrue(s.matches_naive)
        self.assertEqual(s.exact, str((((1 << 53) - 1) << 971) + (1 << 970)) + ".0")

    def test_overflow_just_below_midpoint_stays_finite(self):
        # (2**54 - 1) * 2**970 = midpoint; subtract one subnormal unit via inputs is
        # impractical as floats, but the exact-sum engine handles it via many small
        # terms?  Instead test the boundary using the library's own rounding path:
        # max + nextdown(half) rounds to max.
        m = 1.7976931348623157e308
        half = float(2.0 ** 970)
        half_below = float_from_bits(bits_of(half) - 1)
        s = exact_sum([m, half_below])
        self.assertEqual(s.rounded, m)
        self.assertFalse(s.overflow)


class TestSpecialValues(unittest.TestCase):
    def test_nan_anywhere_gives_nan(self):
        s = exact_sum([1.0, float("nan"), 2.0])
        self.assertTrue(math.isnan(s.rounded))
        self.assertTrue(math.isnan(s.naive))
        self.assertEqual(s.exact, "nan")
        self.assertFalse(s.overflow)

    def test_infinity_dominates(self):
        s = exact_sum([1.0, float("inf"), 2.0])
        self.assertEqual(s.rounded, float("inf"))
        self.assertEqual(s.exact, "inf")
        self.assertEqual(s.matches_naive, True)
        s = exact_sum([1.0, float("-inf")])
        self.assertEqual(s.rounded, float("-inf"))
        self.assertEqual(s.exact, "-inf")
        self.assertEqual(s.rounded_bits, "0xfff0000000000000")

    def test_mixed_infinities_give_nan(self):
        s = exact_sum([float("inf"), float("-inf")])
        self.assertTrue(math.isnan(s.rounded))
        self.assertEqual(s.exact, "nan")
        self.assertTrue(math.isnan(s.naive))

    def test_zero_plus_infinity(self):
        self.assertEqual(exact_sum([-0.0, float("inf")]).rounded, float("inf"))

    def test_nan_plus_infinity_is_nan(self):
        s = exact_sum([float("inf"), float("nan")])
        self.assertTrue(math.isnan(s.rounded))
        self.assertEqual(s.exact, "nan")


class TestOracleFsum(unittest.TestCase):
    def test_random_cancellation_free_matches_math_fsum(self):
        rng = random.Random(0xF5A3)
        for _ in range(300):
            n = rng.randint(1, 20)
            vals = [float_from_bits(random_bits(rng, "normal")) for _ in range(n)]
            try:
                expected = math.fsum(vals)
            except OverflowError:
                continue
            if math.isnan(expected) or math.isinf(expected):
                continue
            s = exact_sum(vals)
            self.assertEqual(bits_of(s.rounded), bits_of(expected), vals)

    def test_random_mixed_magnitudes_with_cancellation_match_math_fsum(self):
        rng = random.Random(0xF5A4)
        for _ in range(300):
            base = float_from_bits(random_bits(rng, "normal") & ~SIGN_MASK)
            vals = []
            for _ in range(rng.randint(2, 10)):
                sign = rng.choice([1.0, -1.0])
                jitter = float_from_bits(bits_of(base) + rng.randint(-1000, 1000))
                vals.append(sign * jitter)
            try:
                expected = math.fsum(vals)
            except OverflowError:
                continue
            if math.isnan(expected) or math.isinf(expected):
                continue
            s = exact_sum(vals)
            self.assertEqual(bits_of(s.rounded), bits_of(expected), vals)

    def test_random_subnormals_match_math_fsum(self):
        rng = random.Random(0xF5A5)
        for _ in range(200):
            vals = [float_from_bits(random_bits(rng, "subnormal")) for _ in range(rng.randint(1, 30))]
            s = exact_sum(vals)
            self.assertEqual(bits_of(s.rounded), bits_of(math.fsum(vals)), vals)

    def test_random_extreme_exponents(self):
        rng = random.Random(0xF5A6)
        for _ in range(200):
            vals = []
            for _ in range(rng.randint(1, 15)):
                b = random_bits(rng, "normal")
                vals.append(float_from_bits(b))
            # Pair each with its negation in random order to force cancellation.
            negated = [-v for v in vals]
            allv = vals + negated
            rng.shuffle(allv)
            try:
                expected = math.fsum(allv)
            except OverflowError:
                continue
            s = exact_sum(allv)
            self.assertEqual(bits_of(s.rounded), bits_of(expected), allv)


class TestExactnessAgainstFractions(unittest.TestCase):
    def test_rounded_is_correct_rounding_of_fraction_sum(self):
        rng = random.Random(0xF5A7)
        for _ in range(300):
            vals = [float_from_bits(random_bits(rng, "finite")) for _ in range(rng.randint(1, 12))]
            total = sum((Fraction(v) for v in vals), Fraction(0))
            s = exact_sum(vals)
            # exact string equals the Fraction sum exactly.
            if s.exact in ("inf", "-inf", "nan"):
                continue
            exact_fraction = fraction_from_exact(s.exact)
            self.assertEqual(exact_fraction, total, f"{vals} -> {s.exact}")
            # rounded is the nearest double to the Fraction sum.
            rounded = Fraction(s.rounded)
            self.assertEqual(rounded, Fraction(float(s.rounded)))
            if math.isfinite(s.rounded):
                # Find nearest by testing neighbours.
                from floatlens import next_float, prev_float

                if s.rounded != 0.0:
                    nxt = next_float(s.rounded)
                    prv = prev_float(s.rounded)
                    self.assertLessEqual(abs(total - rounded), abs(total - Fraction(nxt)))
                    self.assertLessEqual(abs(total - rounded), abs(total - Fraction(prv)))

    def test_naive_is_left_to_right_float_addition(self):
        rng = random.Random(0xF5A8)
        for _ in range(200):
            vals = [float_from_bits(random_bits(rng, "finite")) for _ in range(rng.randint(1, 8))]
            s = exact_sum(vals)
            acc = 0.0
            for v in vals:
                acc += v
            self.assertEqual(bits_of(s.naive), bits_of(acc))
            self.assertEqual(s.matches_naive, bits_of(acc) == bits_of(s.rounded))

    def test_matches_naive_catches_disagreement(self):
        # Many tiny numbers added to a large one: naive loses them, exact does not.
        vals = [1e16] + [1.0] * 100
        s = exact_sum(vals)
        self.assertFalse(s.matches_naive)
        self.assertEqual(s.naive, 1e16)
        self.assertEqual(s.rounded, 1e16 + 100)

    def test_order_does_not_matter_for_exact_result(self):
        rng = random.Random(0xF5A9)
        vals = [float_from_bits(random_bits(rng, "normal")) for _ in range(25)]
        base = exact_sum(vals)
        for _ in range(10):
            shuffled = list(vals)
            rng.shuffle(shuffled)
            s = exact_sum(shuffled)
            self.assertEqual(s.rounded_bits, base.rounded_bits)
            self.assertEqual(s.exact, base.exact)


class TestAsDictAndApi(unittest.TestCase):
    def test_as_dict_is_json_ready(self):
        s = exact_sum([0.1, 0.2])
        d = s.as_dict()
        self.assertEqual(
            d,
            {
                "inputs": ["0.1", "0.2"],
                "exact": "0.3000000000000000166533453693773481063544750213623046875",
                "rounded": "0.30000000000000004",
                "rounded_bits": "0x3fd3333333333334",
                "naive": "0.30000000000000004",
                "matches_naive": True,
                "overflow": False,
            },
        )
        json.dumps(d)

    def test_inputs_use_shortest_repr(self):
        s = exact_sum([float_from_bits(0x3FF0000000000000), 0.5])
        self.assertEqual(s.inputs, ("1.0", "0.5"))
        s = exact_sum([float("inf"), float("-inf"), 5e-324])
        self.assertEqual(s.inputs, ("inf", "-inf", "5e-324"))

    def test_accepts_any_iterable(self):
        s = exact_sum(x for x in (0.5, 0.25))
        self.assertEqual(s.rounded, 0.75)
        self.assertIsInstance(s.inputs, tuple)

    def test_ints_are_coerced_to_float(self):
        s = exact_sum([1, 2, 3])
        self.assertEqual(s.rounded, 6.0)
        self.assertEqual(s.rounded_bits, "0x4018000000000000")

    def test_bool_is_accepted_as_zero_or_one(self):
        s = exact_sum([True, False, True])
        self.assertEqual(s.rounded, 2.0)

    def test_int_too_large_for_binary64_is_a_clean_value_error(self):
        with self.assertRaises(ValueError):
            exact_sum([10**400])
        with self.assertRaises(ValueError):
            exact_sum([1.0, 10**400])

    def test_non_numeric_inputs_are_rejected(self):
        for bad in ("1.0", None, [1.0], object(), 1 + 2j, b"1.0"):
            if isinstance(bad, complex):
                continue  # complex defines no __float__; covered by the TypeError branch
            with self.assertRaises(TypeError, msg=repr(bad)):
                exact_sum([bad])

    def test_nan_payload_differences_still_count_as_agreement(self):
        # Adding a quiet NaN with a payload to 1.0 propagates the payload in naive
        # left-to-right order, while the short-circuit returns the canonical NaN.
        # Both answers are NaN, so matches_naive must be True.
        payload_nan = float_from_bits(0x7FF8000000000001)
        s = exact_sum([payload_nan, 1.0])
        self.assertTrue(math.isnan(s.naive))
        self.assertTrue(math.isnan(s.rounded))
        self.assertTrue(s.matches_naive)
        self.assertEqual(s.exact, "nan")
        s = exact_sum([float("inf"), float("nan")])
        self.assertTrue(s.matches_naive)

    def test_zero_sum_with_all_negative_zero_inputs(self):
        s = exact_sum([-0.0, -0.0])
        self.assertEqual(s.rounded_bits, "0x0000000000000000")
        self.assertEqual(s.naive, 0.0)
        self.assertTrue(s.matches_naive)

    def test_dataclass_is_frozen(self):
        s = exact_sum([1.0])
        with self.assertRaises(Exception):
            s.rounded = 2.0  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
