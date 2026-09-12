#!/usr/bin/env python3
"""One-command check runner for everything built through Step 2.

Usage, from the marketplace root:
    python3 tests/verification/run_checks.py

This script and the four it drives (verify_step1.py, recheck_step1.py,
verify_step2.py, fixture_sites.py) all live in tests/verification/ and locate
the marketplace as parents[2].

What it does, in order:
  1. Checks the Python version and the three dev dependencies are installed.
  2. Runs verify_step1.py   - Step 1 acceptance check (data contract, 14 checks)
  3. Runs recheck_step1.py  - Step 1 adversarial recheck (9 checks)
  4. Runs verify_step2.py   - Step 2 acceptance check (engine, 26 checks against
                              6 local fixture sites served on localhost - no
                              external network is used)
  5. Prints one pass/fail summary and exits non-zero if anything failed.

Nothing here touches the real internet or any file outside the marketplace.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

MARKETPLACE = HERE.parents[1]

REQUIRED_FILES = [
    "verify_step1.py",
    "recheck_step1.py",
    "verify_step2.py",
    "fixture_sites.py",
]

CHECK_SCRIPTS = [
    ("Step 1 — data contract (acceptance)", "verify_step1.py"),
    ("Step 1 — data contract (adversarial recheck)", "recheck_step1.py"),
    ("Step 2 — shared core engine (fixture sites)", "verify_step2.py"),
]

REQUIRED_PACKAGES = ["requests", "bs4", "jsonschema"]


def preflight() -> bool:
    ok = True

    print(f"Python: {sys.version.split()[0]}")
    if sys.version_info < (3, 10):
        print("  WARNING: built and tested on Python 3.11. 3.10 is likely fine; anything older is not.")

    missing = []
    for pkg in REQUIRED_PACKAGES:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if missing:
        ok = False
        print(f"\nMissing packages: {', '.join(missing)}")
        print("Install with:")
        print(f"    pip install -r brand-ai-readiness-audit/requirements-dev.txt")
    else:
        print("Dependencies: requests, beautifulsoup4, jsonschema all importable.")

    print()
    missing_files = [f for f in REQUIRED_FILES if not (HERE / f).exists()]
    if not (MARKETPLACE / "common").is_dir():
        missing_files.append(str(MARKETPLACE / "common"))
    if missing_files:
        ok = False
        print("Missing files/folders next to run_checks.py:")
        for f in missing_files:
            print(f"    - {f}")
        print("\nAll five must sit in the same folder — see the layout in this script's docstring.")
    else:
        print("Layout: all required files found next to run_checks.py.")

    return ok


def run_one(label: str, script: str) -> bool:
    print("\n" + "=" * 70)
    print(f"  {label}")
    print("=" * 70)
    result = subprocess.run([sys.executable, str(HERE / script)], cwd=str(HERE))
    return result.returncode == 0


def main() -> int:
    print("=" * 70)
    print("  brand-ai-readiness-audit — checks through Step 2")
    print("=" * 70 + "\n")

    if not preflight():
        print("\nFix the above, then rerun this script.")
        return 1

    results = [(label, run_one(label, script)) for label, script in CHECK_SCRIPTS]

    print("\n" + "=" * 70)
    print("  SUMMARY")
    print("=" * 70)
    for label, passed in results:
        print(f"  {'PASS' if passed else 'FAIL'}  {label}")

    all_passed = all(p for _, p in results)
    print()
    if all_passed:
        print("All checks passed. Steps 1 and 2 are verified on this machine.")
    else:
        print("At least one check failed — scroll up to the first FAIL for the real error.")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
