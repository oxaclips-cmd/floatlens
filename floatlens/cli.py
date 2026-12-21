"""Command-line interface: ``python -m floatlens <command> ...``

Exit codes
----------
0   success (and: stdout's reader closed the pipe - the remaining output is
    discarded, the status is 0, never 120 with "Exception ignored on flushing")
1   internal / unexpected error, or output that could not be written because
    the device filled up (ENOSPC, EFBIG, EDQUOT)
2   rejected input (malformed literal, bad bits, unknown command, bad usage,
    a file that cannot be opened or read, a file that is not valid UTF-8)
3   a finite value was required but inf/nan was given

Every command accepts ``--json`` and then prints exactly one JSON object on
stdout.  Errors never print a traceback: one diagnostic line goes to stderr.

Streams
-------
* Input (``-f FILE`` and ``-f -``) is always decoded as strict UTF-8, whatever
  the locale says; invalid bytes are a rejected input (exit 2).  It is read
  line by line, so the raw bytes of a huge file are never all held at once.
* Only ``\\n``, ``\\r\\n`` and a lone ``\\r`` end a line.  The other Unicode line
  and paragraph separators (VT, FF, FS, GS, RS, NEL, LS, PS) stay inside the
  line, so a file cannot smuggle two literals in where the grammar allows one.
  An empty file has no items; a final terminator ends the last line; any other
  blank line is kept as an empty string and rejected by the parser.
* A reader that goes away (a closed pipe on stdout) is not an error: the
  remaining output is discarded and the exit status is 0.  Exit status 120 with
  "Exception ignored on flushing sys.stdout" is never produced - not on a
  command's output, not on ``--help``, and not when stdout is closed outright.
  A full disk or file-size limit (ENOSPC, EFBIG, EDQUOT) is different: output
  was lost, so it exits 1 with one ``cannot write output`` diagnostic.
* Diagnostics go to stderr only.  If stderr is closed, or ``sys.stderr`` is
  ``None``, they are dropped: stdout is never used as a fallback, and the exit
  code is still reported (2 or 3).  Diagnostic text is ASCII, so no locale or
  console code page can turn it into an encoding error.
* ``-f`` on a missing, unreadable or directory path, and a read error on an
  open file, are usage errors (exit 2), never "internal error".
"""
from __future__ import annotations

import argparse
import json
import os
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

# OSError numbers that mean "the reader went away": EPIPE, EBADF and EINVAL as
# seen on POSIX and on Windows (a broken pipe there surfaces as EINVAL from
# flush), plus ERROR_BROKEN_PIPE and ERROR_NO_DATA where those are reported.
_WRITE_ERROR_NUMBERS = frozenset({9, 22, 32, 109, 232})

# OSError numbers for a full disk or multi-line write limit.  Unlike a reader
# that went away, these mean output was lost, so they exit 1, not 0.
_STORAGE_FULL_NUMBERS = frozenset({27, 28, 122})  # EFBIG, ENOSPC, EDQUOT (Linux)


class UsageError(Exception):
    """Bad command-line usage (exit code 2)."""


def _shorten(text: str, limit: int = 110) -> str:
    """Shorten untrusted text for a diagnostic line (keeps messages readable on hostile input)."""
    if len(text) <= limit:
        return text
    return f"{text[:limit]}... ({len(text)} chars)"


def _diag(text: str) -> None:
    """Write one diagnostic line to stderr.  Never falls back to stdout, never raises.

    If stderr is ``None`` or its file descriptor is closed the message is
    dropped; the caller still returns the right exit code.  The text is made
    ASCII-safe (non-ASCII characters become ``\\x``, ``\\u`` or ``\\U`` escapes)
    so a console code page or ``PYTHONIOENCODING`` can never turn a diagnostic
    into an encoding error.
    """
    stream = sys.stderr
    if stream is None:
        return
    try:
        stream.write(text.encode("ascii", "backslashreplace").decode("ascii") + "\n")
        stream.flush()
    except (OSError, ValueError):
        _silence(2)


def _silence(fd: int) -> None:
    """Point a standard descriptor at the null device after its reader went away.

    Without this the interpreter's exit-time flush of sys.stdout / sys.stderr
    prints 'Exception ignored on flushing ...' and changes the exit status to
    120.  If the descriptor was already closed, os.open() hands back that same
    number and it already points at the null device; it is then left open on
    purpose so the exit-time flush succeeds silently.
    """
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
    except OSError:
        return
    if devnull == fd:
        return
    try:
        os.dup2(devnull, fd)
    except OSError:
        pass
    finally:
        try:
            os.close(devnull)
        except OSError:
            pass


class _HelpShown(Exception):
    """``-h`` / ``--help`` was requested: the help text is already on stdout."""


class _SilentHelp(argparse.Action):
    """Like argparse's built-in help action, but raises instead of calling ``exit()``.

    argparse's own action raises ``SystemExit(0)`` in the middle of
    ``parse_args``, which would skip our flush of stdout; when stdout is a pipe
    whose reader has already gone, the interpreter's exit-time flush would then
    print 'Exception ignored on flushing sys.stdout' and exit 120.
    """

    def __init__(self, option_strings, dest=argparse.SUPPRESS, default=argparse.SUPPRESS, help=None):
        super().__init__(option_strings=option_strings, dest=dest, default=default, nargs=0, help=help)

    def __call__(self, parser, namespace, values, option_string=None):
        parser.print_help()
        raise _HelpShown


def _open_reader(path: str):
    """Open ``-f`` input: raw bytes from stdin (``-``) or from a binary file object.

    Bytes, not text: the locale's preferred encoding must not decide how input
    is decoded.  ``_read_items`` always decodes strict UTF-8.  Opening is
    deferred until the input is actually read, so a usage error detected while
    parsing arguments (an unknown option, an abbreviated option such as
    ``--jso``, an option missing its argument) cannot leave an open file
    behind.  A missing or unreadable file is bad usage (exit 2), not an
    internal error.
    """
    if path == "-":
        if sys.stdin is None:
            raise UsageError("stdin is not available to read -f -")
        return sys.stdin.buffer
    try:
        return open(path, "rb")
    except OSError as exc:
        raise UsageError(f"cannot read {path!r}: {exc.strerror or exc}") from None


def _is_std_stream(stream) -> bool:
    """True for the process's stdio streams, which must not be closed here."""
    return any(stream is s for s in (sys.stdin, getattr(sys.stdin, "buffer", None), sys.stdout, getattr(sys.stdout, "buffer", None)))


def _close_reader(stream) -> None:
    """Close a stream opened for ``-f FILE`` without raising; never close the process's stdin.

    Anything that goes wrong while closing input is swallowed on purpose: the
    bytes were already read and decoded, and a close failure (EIO on a hung-up
    network mount, a ValueError on an already-closed or detached stream) must
    not turn a successful command into an "internal error" or a traceback.
    """
    if stream is None or _is_std_stream(stream):
        return
    try:
        stream.close()
    except (OSError, ValueError):
        pass


def _drain_stdout() -> None:
    """Flush stdout before returning.  If the reader has gone away the flush fails;
    that is not an error, but the interpreter's exit-time flush would report it as
    'Exception ignored on flushing sys.stdout' and exit status 120, so silence it."""
    if sys.stdout is None:
        return
    try:
        sys.stdout.flush()
    except (OSError, ValueError):
        _silence(1)


def _read_items(stream) -> list[str]:
    r"""Decode strict UTF-8 and split into lines.

    Universal newlines are on, so ``\n``, ``\r\n`` and a lone ``\r`` all end a
    line.  Nothing else does: ``str.splitlines()`` is deliberately not used
    because it also breaks on VT, FF, FS, GS, RS, NEL, LS and PS, which would
    turn ``0.1<VT>0.2`` into two accepted literals.  An empty file has no
    items.  Otherwise a final line terminator ends the last line rather than
    starting an empty one; any other blank line is kept as an empty string so
    the parser can reject it.

    The stream is read one line at a time rather than all at once, so input
    of any size is never held in memory as raw bytes.  The callers still
    collect the decoded strings they need.
    """
    items: list[str] = []
    while True:
        chunk = stream.readline()  # binary: splits on b"\n" only
        if not chunk:
            break
        # A UTF-8 multi-byte sequence never contains 0x0A or 0x0D, so a chunk
        # boundary can never fall inside a character.
        text = chunk.decode("utf-8", errors="strict")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        lines = text.split("\n")
        if lines[-1] == "":
            # The chunk ended with a line terminator: it ends the last line,
            # it does not start an empty one.  A blank line inside the input
            # stays as "" and the parser rejects it.
            lines.pop()
        items.extend(lines)
    return items


class _Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        # Replace argparse's built-in help action (which calls exit() mid-parse)
        # with one that raises _HelpShown, so main() can flush stdout itself.
        add_help = kwargs.pop("add_help", True)
        # Option names are matched exactly: a mistyped or truncated option such
        # as --jso is a usage error, not silently accepted as --json.
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, add_help=False, **kwargs)
        if add_help:
            self.add_argument("-h", "--help", action=_SilentHelp, default=argparse.SUPPRESS, help="show this help message and exit")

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


class _ValueParser(_Parser):
    """Parser for a subcommand that takes ``values`` (``nargs="*"``) plus options.

    argparse's own pattern matcher for ``nargs="*"`` cannot resume after an
    option: it accepts ``parse 1 2 --json`` but rejects ``parse 1 --json 2``
    with "unrecognized arguments: 2".  Here options and values may be given in
    any order.  The tokens are first split into options and positional values
    and handed to argparse as ``options -- values``, so every argparse rule and
    error message is unchanged: unknown options are still "unrecognized
    arguments", ``--json=maybe`` is still "ignored explicit argument", an
    option that needs its argument (``-f``) still consumes the next token when
    that token is not an option, and ``-f`` is still only opened later.

    ``--`` keeps the usual meaning, independently of the Python version:
    everything after it is a literal value, never an option, so
    ``parse -- 1 --json`` rejects ``--json`` as a literal and ``parse --json --
    1 2`` parses ``1`` and ``2``.  The marker may also come after values:
    ``parse --json 1 -- 2`` parses both values, and a second ``--`` after it is
    an ordinary literal.
    """

    def parse_known_args(self, args=None, namespace=None):
        if args is None:
            args = sys.argv[1:]
        args = list(args)
        if not any(a.dest == "values" and a.nargs == "*" for a in self._actions):
            return super().parse_known_args(args, namespace)
        options, positionals = self._split_value_args(args)
        if not options:
            # Nothing to reorder: let argparse handle a plain value list as-is.
            return super().parse_known_args(args, namespace)
        if positionals and positionals[0] == "--":
            # The values already start with the end-of-options marker.
            normalized = options + positionals
        else:
            normalized = options + (["--"] + positionals if positionals else [])
        return super().parse_known_args(normalized, namespace)

    def _split_value_args(self, args: list[str]) -> tuple[list[str], list[str]]:
        options: list[str] = []
        positionals: list[str] = []
        i = 0
        n = len(args)
        while i < n:
            tok = args[i]
            if tok == "--":
                # Everything after '--' is a literal value.  argparse drops the
                # first '--' it sees, so the marker is only passed on when the
                # values start with it; after an earlier value it is just the
                # separator it is natively, and a later '--' stays a literal.
                if not positionals:
                    positionals.append("--")
                positionals.extend(args[i + 1 :])
                break
            parsed = self._parse_optional(tok)
            if parsed is None:
                # Not an option (a literal, '-' or a negative value such as -1e-5).
                positionals.append(tok)
                i += 1
                continue
            # Python 3.11 returns one (action, option, sep, explicit) tuple;
            # 3.12+ returns a list of such tuples.  allow_abbrev is off, so the
            # first tuple decides.
            action, _option_string, _sep, explicit_arg = parsed[0] if isinstance(parsed, list) else parsed
            if action is None:
                # Unknown option: keep it as an option so argparse reports it.
                options.append(tok)
                i += 1
                continue
            if (
                explicit_arg is None
                and action.nargs is None
                and i + 1 < n
                and self._parse_optional(args[i + 1]) is None
            ):
                # An option that requires an argument, followed by a value that
                # is not an option (e.g. -f FILE, or a literal -1e-5): keep them
                # together so the value is not mistaken for a positional.
                options.append(tok)
                options.append(args[i + 1])
                i += 2
                continue
            options.append(tok)
            i += 1
        return options, positionals


def _parse_bits_arg(text: str) -> int:
    """Accept 0x-prefixed 64-bit hex or a plain decimal integer in [0, 2**64).

    Leading/trailing ASCII whitespace (space, tab, CR, LF) and an optional sign
    are tolerated; underscores, non-ASCII digits and non-ASCII whitespace such as
    NBSP or U+2028 are rejected.  Out-of-range values are decided from the digit
    count before any integer is built, so huge inputs are cheap.
    """
    s = text.strip(" \t\r\n")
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
    """Parse a value argument: a bit pattern when ``--bits``/``--as-bits`` is set, else a decimal literal."""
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
        stream = _open_reader(args.file)
        try:
            try:
                items.extend(_read_items(stream))
            except OSError as exc:
                # A read failure (a vanished network file, a device that
                # refuses reads) is bad input, exit 2 - never "internal error",
                # and never mistaken for a broken stdout pipe.
                raise UsageError(f"cannot read input: {exc.strerror or exc}") from None
        finally:
            _close_reader(stream)
    return items


def cmd_parse(args: argparse.Namespace) -> int:
    items = _input_items(args)
    if not items:
        raise UsageError("parse needs at least one literal (or --file / -f -)")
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
    p.add_argument("--file", "-f", metavar="FILE", help="read one value per line from FILE ('-' for stdin, always UTF-8)")
    p.add_argument("--json", action="store_true", help="emit one JSON object on stdout")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="floatlens", description="Exact IEEE 754 binary64 inspection: correctly rounded parsing, shortest formatting, exact values.")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND", parser_class=_ValueParser)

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
            _drain_stdout()
            return EXIT_BAD_INPUT
        code = args.func(args)
        _drain_stdout()
        return code
    except _HelpShown:
        _drain_stdout()
        return EXIT_OK
    except SystemExit as exc:  # defensive: argparse itself should not call exit() any more
        _drain_stdout()
        code = exc.code
        if code is None:
            return EXIT_OK
        return code if isinstance(code, int) else EXIT_INTERNAL
    except UsageError as exc:
        _diag(f"floatlens: usage error: {exc}")
        return EXIT_BAD_INPUT
    except ParseError as exc:
        _diag(f"floatlens: rejected input: {exc}")
        return EXIT_BAD_INPUT
    except NotFiniteError as exc:
        _diag(f"floatlens: not finite: {exc}")
        return EXIT_NOT_FINITE
    except FloatLensError as exc:
        _diag(f"floatlens: error: {exc}")
        return EXIT_BAD_INPUT
    except UnicodeDecodeError as exc:
        _diag(f"floatlens: rejected input: file is not valid UTF-8: {exc}")
        return EXIT_BAD_INPUT
    except OSError as exc:
        # Broken pipe (EPIPE, or Windows' EINVAL), a closed stdout (EBADF), or a
        # reader that went away: not an error of ours.  Silence the exit-time
        # flush and report success; what was written before the reader left is
        # all it asked for.  Errors that name a file (open/read failures) are
        # never write errors.
        if exc.filename is None and (exc.errno in _WRITE_ERROR_NUMBERS or getattr(exc, "winerror", None) in _WRITE_ERROR_NUMBERS or isinstance(exc, BrokenPipeError)):
            _silence(1)
            return EXIT_OK
        if exc.filename is None and exc.errno in _STORAGE_FULL_NUMBERS:
            # The output device filled up (disk full, file size limit, quota):
            # output was lost, so this is a real failure - but the full
            # diagnostic still goes to stderr and the exit-time flush stays quiet.
            _diag(f"floatlens: cannot write output: {exc.strerror or exc}")
            _silence(1)
            return EXIT_INTERNAL
        _diag(f"floatlens: internal error: {type(exc).__name__}: {exc}")
        return EXIT_INTERNAL
    except Exception as exc:  # noqa: BLE001 - never leak a traceback to the user
        _diag(f"floatlens: internal error: {type(exc).__name__}: {exc}")
        return EXIT_INTERNAL
