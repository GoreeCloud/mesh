#!/usr/bin/python3 -I
"""Fixed test-only launcher copied into an independently verified UCLI source root."""
from pathlib import Path
import runpy
import sys

sys.dont_write_bytecode = True
root = Path(__file__).resolve().parent
if not (root / "ucli" / "__main__.py").is_file():
    raise SystemExit("UCLI fixture source unavailable")
sys.path.insert(0, str(root))
sys.argv.insert(1, "documentor")
runpy.run_module("ucli", run_name="__main__")
