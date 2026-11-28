"""Shared pytest configuration and fixtures."""

import os
import sys
from pathlib import Path

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_optimind.db")
os.environ.setdefault("SIMULATED_MODE", "true")
