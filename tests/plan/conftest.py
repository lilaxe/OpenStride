import sys
from pathlib import Path

# The crosscheck invariants live next to the CLI scripts (scripts/plan_check/invariants.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "plan_check"))
