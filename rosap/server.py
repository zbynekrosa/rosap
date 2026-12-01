#!/usr/bin/env python3
"""ROSAP - Application Manager."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent

sys.path.insert(
    0, str(ROOT / "funkce")
)

from web_server import main

if __name__ == "__main__":
    main()
