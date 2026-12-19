"""Run the repository's dependency-free checks from any working directory."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
# These existing modules use pytest functions/fixtures, not unittest discovery.
# They are covered by the optional full pytest command, never silently called
# passing by this script. New test modules default to the offline unittest path.
PYTEST_ONLY = {"test_imports.py", "test_store.py"}


def main() -> int:
    if sys.version_info < (3, 11):
        print("SYMBIOS requires Python 3.11 or newer.", file=sys.stderr)
        return 1
    tests = sorted(p.name for p in (ROOT / "tests").glob("test_*.py")
                   if p.name not in PYTEST_ONLY)
    if not tests:
        print("No standard-library test modules found.", file=sys.stderr)
        return 1
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}

    def run(*args: str) -> int:
        return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, check=False).returncode

    print(f"Python {sys.version.split()[0]} | offline unittest checks", flush=True)
    for name in tests:
        print(f"\n{name}", flush=True)
        status = run("-m", "unittest", "discover", "-s", "tests", "-p", name, "-q")
        if status:
            return status
    status = run("-m", "compileall", "-q", "src", "tests", "scripts")
    if status:
        return status
    status = run("-c", "import sqlite3, praxis, symbios, symbios.model; "
                       "print('SQLite', sqlite3.sqlite_version, '| import smoke passed')")
    if status:
        return status
    print("\nStandard-library checks complete. Pytest-only modules not run: "
          + ", ".join(sorted(PYTEST_ONLY)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
