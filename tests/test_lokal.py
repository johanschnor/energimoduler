"""Udgaven uden Home Assistant. Køres i sin egen Python, hvor Home Assistant ikke kan hentes ind."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROD = Path(__file__).resolve().parent.parent


def test_lokal_udgave_uden_home_assistant():
    r = subprocess.run([sys.executable, "-I", str(ROD / "tests" / "lokal_uden_ha.py")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
