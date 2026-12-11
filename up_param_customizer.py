#!/usr/bin/env python3
"""Zero-install CLI launcher for samsung-up-param-customizer (Termux & desktop ready)."""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from up_param_customizer.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
