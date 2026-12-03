import sys
from pathlib import Path

# Make the package importable as `ask_mci` (its parent folder is ai/).
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
