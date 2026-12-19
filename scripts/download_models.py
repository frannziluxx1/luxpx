"""Download the voice models without opening the app.

Usage: python scripts/download_models.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lux.models import download_voice_models  # noqa: E402

if __name__ == "__main__":
    print(download_voice_models(progress=print))
