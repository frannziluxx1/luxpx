"""LUX entry point (also the PyInstaller target)."""
import sys

from lux.app import run

if __name__ == "__main__":
    sys.exit(run(sys.argv))
