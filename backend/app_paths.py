"""Filesystem locations that work in development and in a PyInstaller build."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "PeakFinder"


def project_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parents[1]


def frontend_dist() -> Path:
    return project_root() / "frontend" / "dist"


def portable_mode() -> bool:
    value = os.environ.get("PEAK_FINDER_PORTABLE", "").strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        return (executable_dir / "PeakFinder.portable").exists()
    return (project_root() / "PeakFinder.portable").exists()


def portable_data_root() -> Path:
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else project_root()
    return base / "PeakFinderData"


def _source_data_dir() -> Path:
    return Path(__file__).resolve().parent / "data"


def user_data_dir() -> Path:
    override = os.environ.get("PEAK_FINDER_DATA_DIR", "").strip()
    if override:
        path = Path(override).expanduser().resolve()
    elif portable_mode():
        path = portable_data_root()
    elif sys.platform == "win32":
        # Use one persistent location for both run.bat and the standalone EXE.
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        path = base / APP_NAME
    elif getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            path = Path.home() / "Library" / "Application Support" / APP_NAME
        else:
            base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
            path = base / "peak-finder"
    else:
        path = _source_data_dir()

    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return user_data_dir() / "peak_finder.db"


def downloads_dir() -> Path:
    """Return the real user Downloads directory, with a test override."""
    override = os.environ.get("PEAK_FINDER_DOWNLOAD_DIR", "").strip()
    if override:
        path = Path(override).expanduser().resolve()
    elif portable_mode():
        path = portable_data_root()
    elif sys.platform == "win32":
        path = None
        try:
            import winreg  # type: ignore

            key_name = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            downloads_guid = "{374DE290-123F-4565-9164-39C4925E467B}"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
                value, _ = winreg.QueryValueEx(key, downloads_guid)
            path = Path(os.path.expandvars(str(value))).expanduser()
        except (ImportError, OSError, ValueError):
            path = None
        if path is None:
            base = Path(os.environ.get("USERPROFILE") or Path.home())
            path = base / "Downloads"
    else:
        path = Path.home() / "Downloads"

    path.mkdir(parents=True, exist_ok=True)
    return path


def unique_download_path(filename: str) -> Path:
    """Choose a collision-free file path without accepting arbitrary folders."""
    safe_name = Path(filename).name
    directory = downloads_dir()
    candidate = directory / safe_name
    if not candidate.exists():
        return candidate

    suffix = Path(safe_name).suffix
    stem = safe_name[: -len(suffix)] if suffix else safe_name
    for index in range(2, 10_000):
        candidate = directory / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
    raise OSError("Could not choose a unique export filename in Downloads.")


def fallback_exports_dir() -> Path:
    """Writable fallback when the operating-system Downloads folder is unavailable."""
    path = user_data_dir() / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_copy(source: str | os.PathLike[str], destination: str | os.PathLike[str]) -> Path:
    """Atomically copy a file so interrupted exports never leave a corrupt final file."""
    source_path = Path(source)
    destination_path = Path(destination)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination_path.with_name(f".{destination_path.name}.partial")
    temporary.unlink(missing_ok=True)
    try:
        shutil.copy2(source_path, temporary)
        os.replace(temporary, destination_path)
    finally:
        temporary.unlink(missing_ok=True)
    return destination_path
