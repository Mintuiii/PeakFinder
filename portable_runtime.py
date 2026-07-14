"""PyInstaller runtime hook for the portable Windows build."""

import os

os.environ["PEAK_FINDER_PORTABLE"] = "1"
