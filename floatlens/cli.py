"""Command-line interface: ``python -m floatlens <command> ...``

Exit codes
----------
0   success
1   internal / unexpected error
2   rejected input (malformed literal, bad bits, unknown command, bad usage)
3   a finite value was required but inf/nan was given

Every command accepts ``--json`` and then prints exactly one JSON object on
stdout.  Errors never print a traceback: one diagnostic line goes to stderr.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from .bits import FloatLensError, NotFiniteError, bits_of, decode_bits, float_of, hex_float
from .decimal_parse import ParseError, parse_bits
from .dragon4 import format_bits
from .exact import breakdown, dyadic_parts, exact_dyadic
from .exactsum import exact_sum
from .ulp import next_float, prev_float, ulp, ulp_distance

EXIT_OK = 0
EXIT_INTERNAL = 1
EXIT_BAD_INPUT = 2
EXIT_NOT_FINITE = 3


class UsageError(Exception):
    """Bad command-line usage (exit code 2)."""


def _shorten(text: str, limit: int = 110) -> str:
    """Shorten untrusted text for a diagnostic line (keeps messages readable on hostile input)."""
    if len(text) <= limit:
        return text
    return f"{text[:limit]}... ({len(text)} chars)"


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise UsageError(message)

    def _parse_optional(self, arg_string: str):
        # argparse only recognises plain negative numbers such as -1 or -1.5 as
        # positional values; tokens like -1e-5, -0.5e3, -inf and -nan would be
        # mistaken for options.  Any token that is a valid floatlens literal is
        # therefore always a positional value.
        if arg_string.startswith("-") and len(arg_string) > 1:
            try:
                parse_bits(arg_string)
            except ParseError:
                pass
            else:
                return None
        return super()._parse_optional(arg_string)


def _parse_bits_arg(text: str) -> int:
    """Accept 0x-prefixed 64-bit hex or a plain decimal integer in [0, 2**64).

    Leading/trailing whitespace and an optional sign are tolerated; underscores
    and non-ASCII digits are rejected.  Out-of-range values are decided from the
    digit count before any integer is built, so huge inputs are cheap.
    """
    s = text.strip()
    is_hex = s[:2].lower() == "0x"
    body = s[2:] if is_hex else s
    negative = body[:1] == "-"
    digits = body[1:] if body[:1] in ("+", "-") else body
    # Only plain ASCII digits (hex digits for 0x) are bit patterns.  int() would
    # also accept underscores and Unicode digits, and refuses very long strings.
    allowed = "0123456789abcdefABCDEF" if is_hex else "0123456789"
    if not digits or any(ch not in allowed for ch in digits):
        raise ParseError(f"not a bit pattern: {_shorten(text)!r}")
    significant = digits.lstrip("0")
    if negative or len(significant) > (16 if is_hex else 20) or (len(significant) == 20 and not is_hex and significant > "18446744073709551615"):
        raise ParseError(f"bit pattern out of range for 64 bits: {_shorten(text)!r}")
    return int(significant, 16 if is_hex else 10) if significant else 0


def _parse_value(value: str, as_bits: bool) -> float:
    """Parse a value argument: 0x-prefixed 16-digit hex is a bit pattern, else a decimal literal."""
    if as_bits:
        return float_of(_parse_bits_arg(value))
    return float_of(parse_bits(value))


def _emit(obj: dict, as_json: bool, lines: Sequence[str]) -> None:
    if as_json:
        print(json.dumps(obj, sort_keys=True))
    else:
        for line in lines:
            print(line)


def _input_items(args: argparse.Namespace) -> list[str]:
    items = list(args.values)
    if args.file is not None:
        items.extend(args.file.read().splitlines())
    return items


def cmd_parse(args: argparse.Namespace) -> int:
    items = _input_items(args)
    if not items:
        raise UsageError("parse needs at least one literal (or --file / --stdin)")
    results = []
    for text in items:
        bits = parse_bits(text)
        results.append({"input": text, "bits": f"0x{bits:016x}", "hex_float": hex_float(bits), "shortest": format_bits(bits)})
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 else results, sort_keys=True))
    else:
        for r in results:
            print(f"{r['input']}  ->  {r['bits']}  {r['hex_float']}  repr {r['shortest']}")
    return EXIT_OK


def cmd_format(args: argparse.Namespace) -> int:
    items = _input_items(args)
    if not items:
        raise UsageError("format needs at least one bit pattern")
    results = []
    for text in items:
        bits = _parse_bits_arg(text)
        results.append({"bits": f"0x{bits:016x}", "shortest": format_bits(bits), "hex_float": hex_float(bits)})
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 else results, sort_keys=True))
    else:
        for r in results:
            print(f"{r['bits']}  ->  {r['shortest']}")
    return EXIT_OK


def cmd_exact(args: argparse.Namespace) -> int:
    items = _input_items(args)
    if not items:
        raise UsageError("exact needs at least one value")
    results = []
    for text in items:
        x = _parse_value(text, args.bits)
        bits = bits_of(x)
        if _is_finite(bits):
            sign, m, e2 = dyadic_parts(bits)
            exact = exact_dyadic(sign, m, e2)
        else:
            exact = format_bits(bits)  # "inf", "-inf", "nan": there is no exact expansion
        results.append({"input": text, "bits": f"0x{bits:016x}", "exact": exact})
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 else results, sort_keys=True))
    else:
        for r in results:
            print(f"{r['input']}  ->  {r['exact']}")
    return EXIT_OK


def _is_finite(bits: int) -> bool:
    return (bits & 0x7FF0_0000_0000_0000) != 0x7FF0_0000_0000_0000


def cmd_bits(args: argparse.Namespace) -> int:
    items = _input_items(args)
    if not items:
        raise UsageError("bits needs at least one value")
    results = []
    for text in items:
        if args.as_bits:
            bits = _parse_bits_arg(text)
        else:
            bits = parse_bits(text)
        info = decode_bits(bits)
        results.append(info)
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 else results, sort_keys=True))
    else:
        for r in results:
            print(f"{r['bits']}  class={r['class']} sign={r['sign']} biased_exponent={r['biased_exponent']} exponent={r['exponent']} mantissa={r['mantissa']} ({r['fraction_hex']}) hex_float={r['hex_float']}")
    return EXIT_OK


def cmd_prev_next(args: argparse.Namespace, direction: str) -> int:
    items = _input_items(args)
    if not items:
        raise UsageError(f"{direction} needs at least one value")
    results = []
    for text in items:
        x = _parse_value(text, args.bits)
        y = next_float(x) if direction == "next" else prev_float(x)
        results.append({"input": text, "result": format_bits(bits_of(y)), "result_bits": f"0x{bits_of(y):016x}", "input_bits": f"0x{bits_of(x):016x}"})
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 else results, sort_keys=True))
    else:
        for r in results:
            print(f"{r['input']}  {direction}  ->  {r['result']}  ({r['result_bits']})")
    return EXIT_OK


def cmd_ulp(args: argparse.Namespace) -> int:
    items = _input_items(args)
    if len(items) == 2:
        a = _parse_value(items[0], args.bits)
        b = _parse_value(items[1], args.bits)
        dist = ulp_distance(a, b)
        obj = {"a": format_bits(bits_of(a)), "b": format_bits(bits_of(b)), "ulp_distance": dist}
        _emit(obj, args.json, [f"ulp_distance({obj['a']}, {obj['b']}) = {dist}"])
        return EXIT_OK
    if not items:
        raise UsageError("ulp needs one value (ulp of it) or two values (ULP distance between them)")
    results = []
    for text in items:
        x = _parse_value(text, args.bits)
        u = ulp(x)
        results.append({"input": text, "ulp": format_bits(bits_of(u)), "ulp_bits": f"0x{bits_of(u):016x}"})
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 else results, sort_keys=True))
    else:
        for r in results:
            print(f"ulp({r['input']}) = {r['ulp']}  ({r['ulp_bits']})")
    return EXIT_OK


def cmd_sum(args: argparse.Namespace) -> int:
    items = _input_items(args)
    if args.raw:
        vals = [float_of(_parse_bits_arg(t)) for t in items]
    else:
        vals = [float_of(parse_bits(t)) for t in items]
    if not vals and not args.allow_empty:
        raise UsageError("sum needs at least one value")
    result = exact_sum(vals)
    d = result.as_dict()
    _emit(d, args.json, [f"exact    {d['exact']}", f"rounded  {d['rounded']}  ({d['rounded_bits']})", f"naive    {d['naive']}", f"naive == rounded: {d['matches_naive']}"])
    return EXIT_OK


def cmd_breakdown(args: argparse.Namespace) -> int:
    items = _input_items(args)
    if not items:
        raise UsageError("info needs at least one value")
    results = []
    for text in items:
        x = _parse_value(text, args.bits)
        results.append(breakdown(x))
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 else results, sort_keys=True))
    else:
        for r in results:
            print(json.dumps(r, indent=2, sort_keys=True))
    return EXIT_OK


def cmd_selftest(args: argparse.Namespace) -> int:
    from .selftest import run_selftest

    ok, lines = run_selftest()
    if args.json:
        print(json.dumps({"ok": ok, "checks": lines}, sort_keys=True))
    else:
        for line in lines:
            print(line)
        print("selftest: OK" if ok else "selftest: FAILED")
    return EXIT_OK if ok else EXIT_INTERNAL


def _add_file_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--file", "-f", type=argparse.FileType("r", encoding="utf-8"), help="read one value per line from FILE ('-' for stdin)")
    p.add_argument("--json", action="store_true", help="emit one JSON object on stdout")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="floatlens", description="Exact IEEE 754 binary64 inspection: correctly rounded parsing, shortest formatting, exact values.")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = sub.add_parser("parse", help="decimal literal -> bits, hex float, shortest repr")
    p.add_argument("values", nargs="*", metavar="LITERAL")
    _add_file_args(p)
    p.set_defaults(func=cmd_parse)

    p = sub.add_parser("format", help="64-bit pattern (hex or decimal) -> shortest repr")
    p.add_argument("values", nargs="*", metavar="BITS")
    _add_file_args(p)
    p.set_defaults(func=cmd_format)

    p = sub.add_parser("exact", help="exact decimal expansion of a value")
    p.add_argument("values", nargs="*", metavar="VALUE")
    p.add_argument("--bits", action="store_true", help="values are bit patterns, not decimal literals")
    _add_file_args(p)
    p.set_defaults(func=cmd_exact)

    p = sub.add_parser("bits", help="field breakdown of a value")
    p.add_argument("values", nargs="*", metavar="VALUE")
    p.add_argument("--as-bits", action="store_true", help="values are bit patterns")
    _add_file_args(p)
    p.set_defaults(func=cmd_bits)

    p = sub.add_parser("info", help="full breakdown (fields, hex, shortest, exact)")
    p.add_argument("values", nargs="*", metavar="VALUE")
    p.add_argument("--bits", action="store_true", help="values are bit patterns")
    _add_file_args(p)
    p.set_defaults(func=cmd_breakdown)

    for name, helptext in (("next", "next representable value"), ("prev", "previous representable value")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("values", nargs="*", metavar="VALUE")
        p.add_argument("--bits", action="store_true", help="values are bit patterns")
        _add_file_args(p)
        p.set_defaults(func=(lambda n: lambda a: cmd_prev_next(a, n))(name))

    p = sub.add_parser("ulp", help="ULP of a value, or ULP distance between two values")
    p.add_argument("values", nargs="*", metavar="VALUE")
    p.add_argument("--bits", action="store_true", help="values are bit patterns")
    _add_file_args(p)
    p.set_defaults(func=cmd_ulp)

    p = sub.add_parser("sum", help="exact sum of values + correctly rounded result")
    p.add_argument("values", nargs="*", metavar="LITERAL")
    p.add_argument("--raw", action="store_true", help="values are bit patterns")
    p.add_argument("--allow-empty", action="store_true", help="accept an empty list (sum is 0)")
    _add_file_args(p)
    p.set_defaults(func=cmd_sum)

    p = sub.add_parser("selftest", help="run built-in self-check")
    p.add_argument("--json", action="store_true", help="emit JSON")
    p.set_defaults(func=cmd_selftest)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if not getattr(args, "command", None):
            parser.print_help()
            return EXIT_BAD_INPUT
        return args.func(args)
    except UsageError as exc:
        print(f"floatlens: usage error: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except ParseError as exc:
        print(f"floatlens: rejected input: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except NotFiniteError as exc:
        print(f"floatlens: not finite: {exc}", file=sys.stderr)
        return EXIT_NOT_FINITE
    except FloatLensError as exc:
        print(f"floatlens: error: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except BrokenPipeError:
        return EXIT_OK
    except UnicodeDecodeError as exc:
        print(f"floatlens: rejected input: file is not valid UTF-8: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except Exception as exc:  # noqa: BLE001 - never leak a traceback to the user
        print(f"floatlens: internal error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_INTERNAL
