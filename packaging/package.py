"""Compatibility entry point for the v2 build."""
from runpy import run_path
from pathlib import Path

if __name__ == "__main__":
    run_path(str(Path(__file__).with_name("studio.py")))
