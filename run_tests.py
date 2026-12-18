#!/usr/bin/env python3
"""Run the whole floatlens test-suite with one command.

    python run_tests.py            # run everything, quiet dots
    python run_tests.py -v         # list every test by name
    python run_tests.py -k parse   # only tests whose id contains "parse"
    python run_tests.py --list     # list test ids without running them

Standard library only (Python 3.11+).  Works from a fresh clone and from any
working directory: the repository root is put on ``sys.path`` here.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _iter_tests(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_tests(item)
        else:
            yield item


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the floatlens test-suite (stdlib unittest).")
    parser.add_argument("-v", "--verbose", action="store_true", help="print every test id as it runs")
    parser.add_argument("-q", "--quiet", action="store_true", help="print only the final summary")
    parser.add_argument("-k", dest="keyword", default=None, help="only run tests whose id contains this text")
    parser.add_argument("-f", "--failfast", action="store_true", help="stop at the first failure")
    parser.add_argument("--list", action="store_true", help="list matching test ids and exit")
    args = parser.parse_args(argv)

    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=os.path.join(ROOT, "tests"), top_level_dir=ROOT, pattern="test_*.py")

    if args.keyword:
        selected = unittest.TestSuite(t for t in _iter_tests(suite) if args.keyword.lower() in t.id().lower())
        suite = selected

    if args.list:
        for test in _iter_tests(suite):
            print(test.id())
        print(f"{len(list(_iter_tests(suite)))} tests")
        return 0

    verbosity = 2 if args.verbose else (0 if args.quiet else 1)
    started = time.perf_counter()
    result = unittest.TextTestRunner(verbosity=verbosity, failfast=args.failfast).run(suite)
    elapsed = time.perf_counter() - started

    failed = len(result.failures) + len(result.errors)
    unexpected = len(result.unexpectedSuccesses)
    print(f"\nran {result.testsRun} tests in {elapsed:.1f}s: "
          f"{result.testsRun - failed - len(result.skipped):,} passed, "
          f"{len(result.failures)} failed, {len(result.errors)} errors, {len(result.skipped)} skipped")
    if unexpected:
        print(f"{unexpected} unexpected successes")
    ok = result.wasSuccessful() and not unexpected
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
