"""Tests for the command-line interface: ``python -m floatlens ...``.

Every test invokes the real entry point in a subprocess so exit codes, stdout,
stderr and JSON output are checked the way a judge would see them.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests.support import ROOT


def run_cli(*args: str, stdin: str | None = None, timeout: float = 60.0) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-m", "floatlens", *args],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=timeout,
    )


class CliTestCase(unittest.TestCase):
    def assertNoTraceback(self, proc: subprocess.CompletedProcess) -> None:
        self.assertNotIn("Traceback (most recent call last)", proc.stderr)
        self.assertNotIn("Traceback (most recent call last)", proc.stdout)


class TestParseCommand(CliTestCase):
    def test_single_literal_human_output(self):
        p = run_cli("parse", "0.1")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stderr, "")
        self.assertIn("0x3fb999999999999a", p.stdout)
        self.assertIn("0x1.999999999999ap-4", p.stdout)
        self.assertIn("0.1", p.stdout)

    def test_single_literal_json_object(self):
        p = run_cli("parse", "0.1", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(
            obj,
            {
                "input": "0.1",
                "bits": "0x3fb999999999999a",
                "hex_float": "0x1.999999999999ap-4",
                "shortest": "0.1",
            },
        )

    def test_multiple_literals_json_list(self):
        p = run_cli("parse", "1", "-0", "inf", "nan", "--json")
        self.assertEqual(p.returncode, 0)
        arr = json.loads(p.stdout)
        self.assertEqual(len(arr), 4)
        self.assertEqual(arr[0]["bits"], "0x3ff0000000000000")
        self.assertEqual(arr[1]["bits"], "0x8000000000000000")
        self.assertEqual(arr[2]["bits"], "0x7ff0000000000000")
        self.assertEqual(arr[3]["bits"], "0x7ff8000000000000")

    def test_negative_literals_are_not_mistaken_for_options(self):
        cases = {
            "-1": "0xbff0000000000000",
            "-1.5": "0xbff8000000000000",
            "-0.5": "0xbfe0000000000000",
            "-0.0": "0x8000000000000000",
            "-1e-5": "0xbee4f8b588e368f1",
            "-2.5E+3": "0xc0a3880000000000",
            "-inf": "0xfff0000000000000",
            "-INFINITY": "0xfff0000000000000",
            "-nan": "0xfff8000000000000",
            "-.5": "0xbfe0000000000000",
        }
        for literal, expected in cases.items():
            p = run_cli("parse", literal, "--json")
            self.assertEqual(p.returncode, 0, f"{literal}: {p.stderr}")
            self.assertEqual(json.loads(p.stdout)["bits"], expected, literal)

    def test_negative_literal_after_flag(self):
        # Even when --json comes first, a leading-dash literal is still positional.
        p = run_cli("parse", "--json", "-1e-5")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["bits"], "0xbee4f8b588e368f1")

    def test_unknown_option_still_rejected(self):
        p = run_cli("parse", "0.1", "--bogus")
        self.assertEqual(p.returncode, 2)
        self.assertNoTraceback(p)

    def test_malformed_literal_exit_2(self):
        for bad in ("", "abc", "1.2.3", "1e", " 1.0", "1_000"):
            p = run_cli("parse", bad)
            self.assertEqual(p.returncode, 2, repr(bad))
            self.assertEqual(p.stdout, "")
            self.assertTrue(p.stderr.startswith("floatlens: "), p.stderr)
            self.assertNoTraceback(p)

    def test_missing_literal_is_usage_error(self):
        p = run_cli("parse")
        self.assertEqual(p.returncode, 2)
        self.assertNoTraceback(p)

    def test_reads_file_and_stdin(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8", newline="\n") as f:
            f.write("1.0\n2.0\ninf\n")
            path = f.name
        try:
            p = run_cli("parse", "--file", path, "--json")
            self.assertEqual(p.returncode, 0)
            arr = json.loads(p.stdout)
            self.assertEqual([r["bits"] for r in arr], ["0x3ff0000000000000", "0x4000000000000000", "0x7ff0000000000000"])
            p = run_cli("parse", "-f", "-", "--json", stdin="0.5\n")
            self.assertEqual(p.returncode, 0)
            self.assertEqual(json.loads(p.stdout)["bits"], "0x3fe0000000000000")
        finally:
            os.unlink(path)

    def test_bad_file_is_usage_error_not_traceback(self):
        p = run_cli("parse", "--file", "definitely-not-a-real-file-xyz.txt")
        self.assertEqual(p.returncode, 2)
        self.assertNoTraceback(p)

    def test_file_with_bad_line_reports_bad_input(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8", newline="\n") as f:
            f.write("1.0\nnot-a-number\n")
            path = f.name
        try:
            p = run_cli("parse", "--file", path, "--json")
            self.assertEqual(p.returncode, 2)
            self.assertEqual(p.stdout, "")
            self.assertNoTraceback(p)
        finally:
            os.unlink(path)

    def test_huge_literal_is_fast(self):
        huge = "1." + "0123456789" * 2000 + "e-10000"  # 20001 significant digits
        p = run_cli("parse", "--json", huge, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["bits"], "0x0000000000000000")


class TestFormatCommand(CliTestCase):
    def test_hex_and_decimal_patterns(self):
        p = run_cli("format", "0x3fb999999999999a", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(
            json.loads(p.stdout),
            {"bits": "0x3fb999999999999a", "shortest": "0.1", "hex_float": "0x1.999999999999ap-4"},
        )
        p = run_cli("format", "4607182418800017408")  # decimal bits of 1.0
        self.assertEqual(p.returncode, 0)
        self.assertIn("1.0", p.stdout)

    def test_special_patterns(self):
        p = run_cli("format", "0x0000000000000001", "0x7ff0000000000000", "0x7ff8000000000000", "--json")
        arr = json.loads(p.stdout)
        self.assertEqual([a["shortest"] for a in arr], ["5e-324", "inf", "nan"])

    def test_bad_bit_pattern_exit_2(self):
        for bad in ("0xzz", "0x10000000000000000", "-1", "1.5", "-0x1"):
            p = run_cli("format", bad)
            self.assertEqual(p.returncode, 2, bad)
            self.assertNoTraceback(p)

    def test_missing_args_usage(self):
        self.assertEqual(run_cli("format").returncode, 2)


class TestExactCommand(CliTestCase):
    def test_exact_of_one_tenth(self):
        p = run_cli("exact", "0.1", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["exact"], "0.1000000000000000055511151231257827021181583404541015625")
        self.assertEqual(obj["bits"], "0x3fb999999999999a")

    def test_exact_via_bits(self):
        p = run_cli("exact", "0x3fb999999999999a", "--bits", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["exact"], "0.1000000000000000055511151231257827021181583404541015625")

    def test_exact_of_infinity_and_nan_prints_name(self):
        p = run_cli("exact", "inf", "nan", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual([r["exact"] for r in json.loads(p.stdout)], ["inf", "nan"])

    def test_exact_multi_human(self):
        p = run_cli("exact", "0.5", "-0.0", "-1e-5")
        self.assertEqual(p.returncode, 0)
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("0.5", lines[0])
        self.assertIn("-0.0", lines[1])
        self.assertTrue(lines[2].startswith("-1e-5  ->  -0.00001"), lines[2])

    def test_exact_bad_input(self):
        p = run_cli("exact", "1..2")
        self.assertEqual(p.returncode, 2)
        self.assertNoTraceback(p)


class TestBitsAndInfoCommands(CliTestCase):
    def test_bits_json(self):
        p = run_cli("bits", "1.0", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["class"], "normal")
        self.assertEqual(obj["biased_exponent"], 1023)
        self.assertEqual(obj["exponent"], 0)
        self.assertEqual(obj["mantissa"], 0)
        self.assertEqual(obj["hex_float"], "0x1.0000000000000p+0")

    def test_bits_as_bits(self):
        p = run_cli("bits", "0x0000000000000001", "--as-bits", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["class"], "subnormal")
        self.assertEqual(obj["exponent"], -1022)
        self.assertEqual(obj["hex_float"], "0x0.0000000000001p-1022")

    def test_bits_human(self):
        p = run_cli("bits", "-0.0")
        self.assertEqual(p.returncode, 0)
        self.assertIn("class=zero", p.stdout)
        self.assertIn("sign=1", p.stdout)

    def test_info_json(self):
        p = run_cli("info", "0.1", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["shortest"], "0.1")
        self.assertEqual(obj["exact"], "0.1000000000000000055511151231257827021181583404541015625")

    def test_info_inf_json(self):
        p = run_cli("info", "inf", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["class"], "inf")
        self.assertIsNone(obj["exact"])

    def test_info_negative_literal(self):
        p = run_cli("info", "-1e-5", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["bits"], "0xbee4f8b588e368f1")
        self.assertEqual(obj["exponent"], -17)
        self.assertEqual(obj["hex_float"], "-0x1.4f8b588e368f1p-17")


class TestNextPrevUlpCommands(CliTestCase):
    def test_next_and_prev(self):
        p = run_cli("next", "1.0", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["result"], "1.0000000000000002")
        self.assertEqual(obj["result_bits"], "0x3ff0000000000001")
        self.assertEqual(obj["input_bits"], "0x3ff0000000000000")

        p = run_cli("prev", "1.0", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["result"], "0.9999999999999999")

    def test_next_with_bits_flag(self):
        p = run_cli("next", "0x7fefffffffffffff", "--bits", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["result"], "inf")
        p = run_cli("prev", "0x0000000000000001", "--bits", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["result"], "0.0")

    def test_next_negative_literal(self):
        p = run_cli("next", "-1e-5", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["result"], "-9.999999999999999e-06")
        self.assertEqual(json.loads(p.stdout)["result_bits"], "0xbee4f8b588e368f0")

    def test_next_nan_exit_3(self):
        p = run_cli("next", "nan")
        self.assertEqual(p.returncode, 3)
        self.assertEqual(p.stdout, "")
        self.assertTrue(p.stderr.startswith("floatlens: not finite:"), p.stderr)
        self.assertNoTraceback(p)
        p = run_cli("prev", "nan")
        self.assertEqual(p.returncode, 3)

    def test_nan_without_dash_parses_as_literal(self):
        # "nan" has no leading dash, so it reaches the library; "-nan" is also a literal.
        p = run_cli("parse", "-nan", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["bits"], "0xfff8000000000000")

    def test_ulp_single_value(self):
        p = run_cli("ulp", "1.0", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["ulp"], "2.220446049250313e-16")
        self.assertEqual(obj["ulp_bits"], "0x3cb0000000000000")

    def test_ulp_distance_two_values(self):
        p = run_cli("ulp", "1.0", "1.0000000000000002", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["ulp_distance"], 1)
        self.assertEqual(obj["a"], "1.0")
        self.assertEqual(obj["b"], "1.0000000000000002")

    def test_ulp_distance_negative(self):
        p = run_cli("ulp", "1.0", "0.5", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["ulp_distance"], -(1 << 52))

    def test_ulp_distance_nan_exit_3(self):
        p = run_cli("ulp", "1.0", "nan")
        self.assertEqual(p.returncode, 3)
        self.assertNoTraceback(p)
        p = run_cli("ulp", "nan")
        self.assertEqual(p.returncode, 3)

    def test_ulp_of_inf_exit_3(self):
        p = run_cli("ulp", "inf")
        self.assertEqual(p.returncode, 3)
        self.assertNoTraceback(p)


class TestSumCommand(CliTestCase):
    def test_sum_classic(self):
        p = run_cli("sum", "0.1", "0.2", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["exact"], "0.3000000000000000166533453693773481063544750213623046875")
        self.assertEqual(obj["rounded"], "0.30000000000000004")
        self.assertEqual(obj["rounded_bits"], "0x3fd3333333333334")
        self.assertEqual(obj["naive"], "0.30000000000000004")
        self.assertTrue(obj["matches_naive"])
        self.assertFalse(obj["overflow"])
        self.assertEqual(obj["inputs"], ["0.1", "0.2"])

    def test_sum_cancellation_human(self):
        p = run_cli("sum", "1e100", "1.0", "-1e100")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("exact    1.0", p.stdout)
        self.assertIn("rounded  1.0", p.stdout)
        self.assertIn("naive == rounded: False", p.stdout)

    def test_sum_empty_requires_flag(self):
        p = run_cli("sum")
        self.assertEqual(p.returncode, 2)
        p = run_cli("sum", "--allow-empty", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["rounded"], "0.0")
        self.assertEqual(obj["exact"], "0.0")

    def test_sum_raw_bits(self):
        p = run_cli("sum", "--raw", "0x3ff0000000000000", "0x3ff0000000000000", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["rounded"], "2.0")

    def test_sum_with_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8", newline="\n") as f:
            f.write("0.1\n0.2\n")
            path = f.name
        try:
            p = run_cli("sum", "--file", path, "--json")
            self.assertEqual(p.returncode, 0)
            self.assertEqual(json.loads(p.stdout)["rounded"], "0.30000000000000004")
        finally:
            os.unlink(path)

    def test_sum_with_negative_literals(self):
        p = run_cli("sum", "1.5", "-0.5", "-1e0", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["rounded"], "0.0")

    def test_sum_bad_literal_exit_2(self):
        p = run_cli("sum", "0.1", "oops")
        self.assertEqual(p.returncode, 2)
        self.assertNoTraceback(p)


class TestSelftestAndTopLevel(CliTestCase):
    def test_selftest_passes(self):
        p = run_cli("selftest")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("PASS", p.stdout)
        self.assertIn("selftest: OK", p.stdout)

    def test_selftest_json(self):
        p = run_cli("selftest", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertTrue(obj["ok"])
        self.assertGreaterEqual(len(obj["checks"]), 16)

    def test_no_command_prints_help_exit_2(self):
        p = run_cli()
        self.assertEqual(p.returncode, 2)
        self.assertIn("usage:", p.stdout.lower())
        self.assertNoTraceback(p)

    def test_unknown_command_exit_2(self):
        p = run_cli("frobnicate")
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Traceback", p.stderr)

    def test_help_exits_zero(self):
        p = run_cli("--help")
        self.assertEqual(p.returncode, 0)
        for name in ("parse", "format", "exact", "bits", "info", "next", "prev", "ulp", "sum", "selftest"):
            self.assertIn(name, p.stdout)

    def test_json_output_is_one_line(self):
        for args in (
            ("parse", "0.1", "--json"),
            ("format", "0x3ff0000000000000", "--json"),
            ("bits", "0.1", "--json"),
            ("info", "0.1", "--json"),
            ("next", "1.0", "--json"),
            ("ulp", "1.0", "--json"),
            ("sum", "0.1", "0.2", "--json"),
            ("selftest", "--json"),
        ):
            p = run_cli(*args)
            self.assertEqual(p.returncode, 0, args)
            self.assertEqual(len(p.stdout.strip().splitlines()), 1, args)
            json.loads(p.stdout)


class TestStrictBitPatterns(CliTestCase):
    """Bit-pattern arguments are strict: plain ASCII digits only, 64-bit range."""

    def test_plain_hex_and_decimal_accepted(self):
        cases = {
            "0x3ff0000000000000": "0x3ff0000000000000",
            "0X3FF0000000000000": "0x3ff0000000000000",
            "4607182418800017408": "0x3ff0000000000000",
            " 0x10 ": "0x0000000000000010",
            "+16": "0x0000000000000010",
            "0x0000000000000010": "0x0000000000000010",
            "000000": "0x0000000000000000",
        }
        for text, expected_bits in cases.items():
            p = run_cli("format", text, "--json")
            self.assertEqual(p.returncode, 0, (text, p.stderr))
            self.assertEqual(json.loads(p.stdout)["bits"], expected_bits)

    def test_underscores_and_unicode_digits_rejected(self):
        for text in ("1_0", "0x1_0", "\u0661\u0666", "\uff11\uff16", "0x\u0661\u0660"):
            p = run_cli("format", text)
            self.assertEqual(p.returncode, 2, text)
            self.assertNoTraceback(p)
            self.assertIn("not a bit pattern", p.stderr)
            self.assertEqual(p.stdout, "")

    def test_out_of_range_rejected(self):
        for text in ("-1", "18446744073709551616", "0x10000000000000000", "0x" + "f" * 17):
            p = run_cli("format", text)
            self.assertEqual(p.returncode, 2, text)
            self.assertNoTraceback(p)
            self.assertIn("out of range", p.stderr)

    def test_huge_bit_argument_is_rejected_quickly_and_compactly(self):
        p = run_cli("format", "9" * 5000)

        self.assertEqual(p.returncode, 2)
        self.assertNoTraceback(p)
        self.assertIn("out of range for 64 bits", p.stderr)
        self.assertLess(len(p.stderr), 400)

    def test_huge_hex_bit_argument_rejected_compactly(self):
        p = run_cli("format", "0x" + "f" * 5000)
        self.assertEqual(p.returncode, 2)
        self.assertNoTraceback(p)
        self.assertIn("out of range for 64 bits", p.stderr)
        self.assertLess(len(p.stderr), 400)

    def test_max_uint64_accepted(self):
        p = run_cli("format", "18446744073709551615", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["bits"], "0xffffffffffffffff")
        self.assertEqual(obj["shortest"], "nan")


class TestCompactErrorsAndEncoding(CliTestCase):
    def test_long_invalid_literal_error_is_shortened(self):
        p = run_cli("parse", "1" * 500 + "x")
        self.assertEqual(p.returncode, 2)
        self.assertNoTraceback(p)
        self.assertIn("not a decimal literal", p.stderr)
        self.assertIn("(501 chars)", p.stderr)
        self.assertLess(len(p.stderr), 400)

    def test_non_ascii_literal_is_rejected_without_traceback(self):
        p = run_cli("parse", "\u0661\u0662\u0663")
        self.assertEqual(p.returncode, 2)
        self.assertNoTraceback(p)
        self.assertIn("not a decimal literal", p.stderr)
        self.assertEqual(p.stdout, "")

    def test_invalid_utf8_file_rejected_without_traceback(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".txt", delete=False) as f:
            f.write(b"0.1\n\xff\xfe\x00bad\n")
            path = f.name
        try:
            for cmd in ("parse", "sum", "format"):
                p = run_cli(cmd, "--file", path)
                self.assertEqual(p.returncode, 2, cmd)
                self.assertNoTraceback(p)
                self.assertIn("not valid UTF-8", p.stderr)
                self.assertEqual(p.stdout, "")
        finally:
            os.unlink(path)

    def test_nul_byte_in_file_line_rejected(self):
        # Windows command lines cannot carry NUL, but a file can.
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8", newline="\n") as f:
            f.write("0.5\n0.1\x00\n")
            path = f.name
        try:
            p = run_cli("parse", "--file", path)
            self.assertEqual(p.returncode, 2)
            self.assertNoTraceback(p)
            self.assertIn("not a decimal literal", p.stderr)
        finally:
            os.unlink(path)


class TestIntermixedOptions(CliTestCase):
    """Options and values may be given in any order, and ``--`` ends the options.

    argparse's own ``nargs="*"`` matcher accepts ``parse 1 2 --json`` but
    rejects ``parse 1 --json 2``; the value subcommands accept both, on every
    supported Python version, with the same error messages for bad usage.
    """

    def test_option_between_values(self):
        p = run_cli("parse", "1", "--json", "2")
        self.assertEqual(p.returncode, 0, p.stderr)
        arr = json.loads(p.stdout)
        self.assertEqual([r["input"] for r in arr], ["1", "2"])
        self.assertEqual([r["bits"] for r in arr], ["0x3ff0000000000000", "0x4000000000000000"])

        p = run_cli("parse", "1", "--json", "2", "3")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([r["bits"] for r in json.loads(p.stdout)], ["0x3ff0000000000000", "0x4000000000000000", "0x4008000000000000"])

    def test_every_value_command_accepts_intermixed_options(self):
        b1, b2 = "0x3ff0000000000000", "0x4000000000000000"

        def load(*argv: str):
            p = run_cli(*argv)
            self.assertEqual(p.returncode, 0, f"{argv}: {p.stderr}")
            self.assertEqual(p.stderr, "", argv)
            self.assertEqual(len(p.stdout.splitlines()), 1, argv)
            return json.loads(p.stdout)

        arr = load("format", b1, "--json", b2)
        self.assertEqual([r["bits"] for r in arr], [b1, b2])
        self.assertEqual([r["shortest"] for r in arr], ["1.0", "2.0"])

        arr = load("exact", "0.5", "--json", "-0.0")
        self.assertEqual([r["input"] for r in arr], ["0.5", "-0.0"])
        self.assertEqual([r["bits"] for r in arr], ["0x3fe0000000000000", "0x8000000000000000"])

        arr = load("bits", "1.0", "--json", "-0.0")
        self.assertEqual([r["bits"] for r in arr], ["0x3ff0000000000000", "0x8000000000000000"])
        self.assertEqual([r["class"] for r in arr], ["normal", "zero"])

        arr = load("info", "1.0", "--json", "2.0")
        self.assertEqual([r["bits"] for r in arr], [b1, b2])
        self.assertEqual([r["shortest"] for r in arr], ["1.0", "2.0"])

        arr = load("next", "1.0", "--json", "2.0")
        self.assertEqual([r["result_bits"] for r in arr], ["0x3ff0000000000001", "0x4000000000000001"])
        self.assertEqual([r["result"] for r in arr], ["1.0000000000000002", "2.0000000000000004"])

        arr = load("prev", "1.0", "--json", "2.0")
        self.assertEqual([r["result_bits"] for r in arr], ["0x3fefffffffffffff", "0x3fffffffffffffff"])
        self.assertEqual([r["result"] for r in arr], ["0.9999999999999999", "1.9999999999999998"])

        obj = load("ulp", "1.0", "--json", "1.5")
        self.assertEqual(obj["a"], "1.0")
        self.assertEqual(obj["b"], "1.5")
        self.assertEqual(obj["ulp_distance"], 1 << 51)

        obj = load("sum", "0.1", "--json", "0.2")
        self.assertEqual(obj["rounded"], "0.30000000000000004")
        self.assertEqual(obj["rounded_bits"], "0x3fd3333333333334")
        self.assertEqual(obj["inputs"], ["0.1", "0.2"])

    def test_value_flags_work_after_values(self):
        a, b = "0x3ff0000000000000", "0x4000000000000000"
        p = run_cli("exact", "--bits", a, "--json", b)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([r["exact"] for r in json.loads(p.stdout)], ["1.0", "2.0"])
        self.assertEqual([r["input"] for r in json.loads(p.stdout)], [a, b])

        p = run_cli("bits", a, "--as-bits", "--json", b)
        self.assertEqual(p.returncode, 0, p.stderr)
        arr = json.loads(p.stdout)
        self.assertEqual([r["bits"] for r in arr], [a, b])
        self.assertEqual([r["class"] for r in arr], ["normal", "normal"])

        p = run_cli("sum", "--raw", a, "--json", b)
        self.assertEqual(p.returncode, 0, p.stderr)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["rounded"], "3.0")
        self.assertEqual(obj["inputs"], ["1.0", "2.0"])

    def test_negative_literals_on_both_sides_of_an_option(self):
        p = run_cli("parse", "-1e-5", "--json", "2", "-nan")
        self.assertEqual(p.returncode, 0, p.stderr)
        arr = json.loads(p.stdout)
        self.assertEqual([r["bits"] for r in arr], ["0xbee4f8b588e368f1", "0x4000000000000000", "0xfff8000000000000"])
        self.assertEqual([r["input"] for r in arr], ["-1e-5", "2", "-nan"])

        p = run_cli("sum", "0.1", "-0.2", "--json", "-1e-5")
        self.assertEqual(p.returncode, 0, p.stderr)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["rounded"], "-0.10001")
        self.assertEqual(len(obj["inputs"]), 3)

    def test_file_option_and_values_in_any_order(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8", newline="\n") as f:
            f.write("2.5\n")
            path = f.name
        try:
            p = run_cli("parse", "1", "--json", "-f", path, "3")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual([r["input"] for r in json.loads(p.stdout)], ["1", "3", "2.5"])
            p = run_cli("parse", "-f", path, "1", "--json")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual([r["input"] for r in json.loads(p.stdout)], ["1", "2.5"])
            p = run_cli("parse", "--json", "-f", path)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(p.stdout)["input"], "2.5")
        finally:
            os.unlink(path)

    def test_stdin_file_option_after_values(self):
        p = run_cli("parse", "1", "-f", "-", "--json", "3", stdin="2.5\n")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([r["input"] for r in json.loads(p.stdout)], ["1", "3", "2.5"])

    def test_usage_errors_are_unchanged(self):
        # A bad option after values is still an error, never a literal.
        for argv in (
            ("parse", "1", "--bogus", "2"),
            ("parse", "1", "--jso", "2"),
            ("parse", "1", "-x", "2"),
            ("parse", "1", "--json=maybe"),
            ("parse", "1", "-f"),
            ("parse", "-f", "--json", "1"),
            ("parse", "1", "-hf", "2"),
            ("parse", "--json", "--bits", "1"),
            ("selftest", "--json", "extra"),
        ):
            p = run_cli(*argv)
            self.assertEqual(p.returncode, 2, argv)
            self.assertEqual(p.stdout, "", argv)
            self.assertIn("floatlens: usage error:", p.stderr, argv)
            self.assertNoTraceback(p)

    def test_double_dash_makes_everything_after_it_a_literal(self):
        p = run_cli("parse", "--", "1", "--json")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, "")
        self.assertIn("rejected input: not a decimal literal: '--json'", p.stderr)
        self.assertNoTraceback(p)

        p = run_cli("parse", "--json", "--", "1", "-2")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([r["input"] for r in json.loads(p.stdout)], ["1", "-2"])

        p = run_cli("parse", "1", "--", "-2")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(p.stdout.splitlines()), 2)
        self.assertIn("1  ->  0x3ff0000000000000", p.stdout)
        self.assertIn("-2  ->  0xc000000000000000", p.stdout)

        # A flag-looking literal after -- is parsed as a value of the type in force.
        p = run_cli("exact", "--bits", "--", "--bits", "0x3ff0000000000000")
        self.assertEqual(p.returncode, 2)
        self.assertIn("not a bit pattern: '--bits'", p.stderr)
        p = run_cli("parse", "--json", "--", "--", "1")
        self.assertEqual(p.returncode, 2)
        self.assertIn("not a decimal literal: '--'", p.stderr)

    def test_double_dash_after_a_value_is_a_plain_separator(self):
        # '--' mid-list ends the options, exactly as it does when no option is
        # present; a second '--' after it is then an ordinary literal.
        p = run_cli("parse", "--json", "1", "--", "2")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([r["input"] for r in json.loads(p.stdout)], ["1", "2"])
        self.assertEqual([r["bits"] for r in json.loads(p.stdout)], ["0x3ff0000000000000", "0x4000000000000000"])

        p = run_cli("sum", "0.1", "--json", "0.2", "--", "0.3")
        self.assertEqual(p.returncode, 0, p.stderr)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["inputs"], ["0.1", "0.2", "0.3"])
        self.assertEqual(obj["rounded"], "0.6")
        self.assertEqual(obj["rounded_bits"], "0x3fe3333333333333")

        p = run_cli("parse", "--json", "1", "--", "-2")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([r["input"] for r in json.loads(p.stdout)], ["1", "-2"])

        p = run_cli("parse", "--json", "1", "--", "--", "2")
        self.assertEqual(p.returncode, 2)
        self.assertIn("not a decimal literal: '--'", p.stderr)
        self.assertNoTraceback(p)

        p = run_cli("parse", "--json", "1", "--")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["input"], "1")

        p = run_cli("parse", "--json", "--", "-f", "x")
        self.assertEqual(p.returncode, 2)
        self.assertIn("not a decimal literal: '-f'", p.stderr)
        self.assertNoTraceback(p)

        p = run_cli("parse", "--json", "-f", "--", "1")
        self.assertEqual(p.returncode, 2)
        self.assertIn("expected one argument", p.stderr)
        self.assertNoTraceback(p)

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8", newline="\n") as f:
            f.write("2.5\n")
            path = f.name
        try:
            p = run_cli("parse", "--json", "-f", path, "--", "1")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual([r["input"] for r in json.loads(p.stdout)], ["1", "2.5"])
        finally:
            os.unlink(path)

    def test_double_dash_with_no_values_is_a_usage_error(self):
        p = run_cli("parse", "--json", "--")
        self.assertEqual(p.returncode, 2)
        self.assertIn("needs at least one literal", p.stderr)
        self.assertNoTraceback(p)
        p = run_cli("parse", "--")
        self.assertEqual(p.returncode, 2)
        self.assertIn("needs at least one literal", p.stderr)
        self.assertNoTraceback(p)
        p = run_cli("parse", "--", "--json")
        self.assertEqual(p.returncode, 2)
        self.assertIn("not a decimal literal: '--json'", p.stderr)
        self.assertNoTraceback(p)

    def test_options_do_not_emit_python_warnings(self):
        # The reordering avoids argparse's parse_intermixed_args, which warns on
        # Python 3.11; run with -W error to prove the new path is quiet.
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        for argv in (("parse", "1", "--json", "2"), ("parse", "--", "1", "--json"), ("parse", "--json", "--", "1", "2")):
            p = subprocess.run(
                [sys.executable, "-X", "dev", "-W", "error", "-m", "floatlens", *argv],
                cwd=ROOT,
                input="",
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=60,
            )
            self.assertEqual(p.returncode, 0 if argv != ("parse", "--", "1", "--json") else 2, argv)
            self.assertNotIn("Warning", p.stderr, argv)


if __name__ == "__main__":
    unittest.main()
