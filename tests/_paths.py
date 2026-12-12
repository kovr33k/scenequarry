"""Paths shared by the tests: repository root, CLI and the SKILL.md pair.

Importing this module has the side effect of adding `scripts/` to `sys.path`,
exactly as each test file does today at its own top; here it happens only once,
on import.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "gb.py"
SKILLS = (ROOT / "SKILL.md", ROOT / "skills" / "scenequarry" / "SKILL.md")

sys.path.insert(0, str(ROOT / "scripts"))
