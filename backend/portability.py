"""Reliable CSV exports and portable full-data backups."""

from __future__ import annotations

import csv
import io
import json
import math
import os
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from . import db
from .app_paths import downloads_dir, fallback_exports_dir, portable_mode, safe_copy, user_data_dir
from .osu_client import gameplay_mod_acronyms, mod_acronyms

BACKUP_FORMAT = "peak-finder-backup"
BACKUP_FORMAT_VERSION = 1
BACKUP_DATABASE_NAME = "peak_finder.db"
BACKUP_MANIFEST_NAME = "manifest.json"
MAX_BACKUP_BYTES = 512 * 1024 * 1024
MAX_HTML_REPORT_BYTES = 32 * 1024 * 1024

CSV_FIELDS = [
    "star_rating",
    "star_rating_exact",
    "artist",
    "title",
    "difficulty_name",
    "ruleset",
    "client",
    "mods",
    "api_mods",
    "pp",
    "accuracy",
    "rank_grade",
    "rank_source",
    "max_combo",
    "score_value",
    "ended_at",
    "beatmap_id",
    "score_id",
    "is_peak",
    "manual",
    "stable_verified",
]


def _stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d-%H%M%S")


def _unique_path(directory: Path, filename: str) -> Path:
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    for index in range(2, 1000):
        alternative = directory / f"{stem}-{index}{suffix}"
        if not alternative.exists():
            return alternative
    raise OSError("Could not create a unique export filename.")


def _export_directories() -> list[tuple[Path, bool]]:
    """Resolve export destinations without letting Downloads block fallback."""
    destinations: list[tuple[Path, bool]] = []
    last_error: OSError | None = None
    for factory, is_downloads in (
        (downloads_dir, True),
        (fallback_exports_dir, False),
    ):
        try:
            destinations.append((factory(), is_downloads))
        except OSError as exc:
            last_error = exc
    if not destinations:
        raise OSError("Peak Finder could not find a writable export folder.") from last_error
    return destinations


def _save_bytes(data: bytes, filename: str) -> tuple[Path, bool]:
    last_error: OSError | None = None
    for directory, is_downloads in _export_directories():
        try:
            destination = _unique_path(directory, filename)
            temporary = destination.with_name(f".{destination.name}.partial")
            temporary.unlink(missing_ok=True)
            try:
                temporary.write_bytes(data)
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
            return destination, is_downloads
        except OSError as exc:
            last_error = exc
    raise OSError("Peak Finder could not write the export file.") from last_error


def _save_file(source: Path, filename: str) -> tuple[Path, bool]:
    last_error: OSError | None = None
    for directory, is_downloads in _export_directories():
        try:
            destination = _unique_path(directory, filename)
            safe_copy(source, destination)
            return destination, is_downloads
        except OSError as exc:
            last_error = exc
    raise OSError("Peak Finder could not write the export file.") from last_error


def build_csv(view: Literal["peaks", "all"] = "peaks") -> tuple[bytes, int]:
    threshold = float(db.get_settings(include_secret=False)["min_star_rating"])
    rows = db.all_passes(threshold, view=view)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=CSV_FIELDS, lineterminator="\r\n")
    writer.writeheader()
    for row in rows:
        item = {key: row.get(key) for key in CSV_FIELDS}
        exact_sr = row.get("star_rating")
        item["star_rating_exact"] = exact_sr
        item["star_rating"] = (
            math.floor((float(exact_sr) + 1e-9) * 10) / 10
            if exact_sr is not None
            else None
        )
        item["client"] = "osu!stable"
        item["mods"] = "+".join(gameplay_mod_acronyms(row.get("mods") or [])) or "NM"
        item["api_mods"] = "+".join(mod_acronyms(row.get("mods") or [])) or "CL"
        item["stable_verified"] = bool(row.get("is_stable"))
        writer.writerow(item)
    # UTF-8 BOM makes non-ASCII map metadata open correctly in Windows Excel.
    return output.getvalue().encode("utf-8-sig"), len(rows)


def save_csv(view: Literal["peaks", "all"] = "peaks") -> dict[str, Any]:
    payload, row_count = build_csv(view)
    filename = f"Peak-Finder-{view}-{_stamp()}.csv"
    path, in_downloads = _save_bytes(payload, filename)
    return {
        "ok": True,
        "filename": path.name,
        "path": str(path),
        "rows": row_count,
        "size_bytes": len(payload),
        "saved_to_downloads": in_downloads,
    }


def save_html_report(content: str, row_count: int = 0) -> dict[str, Any]:
    """Save a self-contained visual report through the reliable backend path."""
    if not isinstance(content, str) or not content.strip():
        raise ValueError("The HTML report is empty.")
    payload = content.encode("utf-8")
    if len(payload) > MAX_HTML_REPORT_BYTES:
        raise ValueError("The HTML report is larger than the supported 32 MB limit.")
    lowered = content.lstrip().lower()
    if not (lowered.startswith("<!doctype html") or lowered.startswith("<html")):
        raise ValueError("The report payload is not a complete HTML document.")
    filename = f"Peak-Finder-visual-report-{_stamp()}.html"
    path, in_downloads = _save_bytes(payload, filename)
    return {
        "ok": True,
        "filename": path.name,
        "path": str(path),
        "rows": max(0, int(row_count)),
        "size_bytes": len(payload),
        "saved_to_downloads": in_downloads,
    }


def create_backup(app_version: str) -> dict[str, Any]:
    summary = db.portability_summary()
    created_at = datetime.now(timezone.utc).isoformat()
    filename = f"Peak-Finder-backup-{_stamp()}.pfbackup"

    temp_root = user_data_dir() / "tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="backup-", dir=temp_root) as folder:
        work = Path(folder)
        private_snapshot = db.backup_database(work / "peak_finder-private.db")
        snapshot = work / BACKUP_DATABASE_NAME
        # Portable backups intentionally omit the private OAuth secret. On a
        # same-computer restore, the existing secret is preserved when the
        # account and client ID match. A moved backup only needs the secret
        # entered once; the expensive score history and star cache remain.
        with sqlite3.connect(private_snapshot) as private_db:
            private_db.execute(
                "UPDATE settings SET value='\"\"' WHERE key='osu_client_secret'"
            )
            private_db.commit()

            # A source database can be in WAL mode. Backing the redacted
            # logical state into a fresh target guarantees the archive contains
            # a complete single database file rather than depending on a
            # sibling WAL file that would not be bundled.
            with sqlite3.connect(snapshot) as portable_db:
                private_db.backup(portable_db)
                redacted = portable_db.execute(
                    "SELECT value FROM settings WHERE key='osu_client_secret'"
                ).fetchone()
                check = portable_db.execute("PRAGMA quick_check").fetchone()
                if not redacted or json.loads(redacted[0]) != "":
                    raise RuntimeError("The OAuth secret could not be removed from the backup.")
                if not check or str(check[0]).lower() != "ok":
                    raise RuntimeError("The portable backup database failed validation.")
        archive = work / filename
        manifest = {
            "format": BACKUP_FORMAT,
            "format_version": BACKUP_FORMAT_VERSION,
            "app_version": app_version,
            "created_at": created_at,
            "database_file": BACKUP_DATABASE_NAME,
            "contains_oauth_credentials": False,
            "summary": summary,
        }
        readme = (
            "Peak Finder portable backup\n\n"
            "Restore this file from Settings > Data backup & transfer. It contains the full "
            "score library, scan progress, difficulty cache, and settings. The private "
            "osu! OAuth secret is excluded. On a new computer, enter that secret once "
            "after restoring; the full history does not need to run again.\n"
        )
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
            bundle.write(snapshot, BACKUP_DATABASE_NAME)
            bundle.writestr(BACKUP_MANIFEST_NAME, json.dumps(manifest, indent=2, sort_keys=True))
            bundle.writestr("README.txt", readme)
        path, in_downloads = _save_file(archive, filename)

    return {
        "ok": True,
        "filename": path.name,
        "path": str(path),
        "size_bytes": path.stat().st_size,
        "saved_to_downloads": in_downloads,
        "summary": summary,
        "contains_oauth_credentials": False,
    }


def _write_database_member(bundle: zipfile.ZipFile, member: zipfile.ZipInfo, destination: Path) -> None:
    if member.file_size <= 0 or member.file_size > MAX_BACKUP_BYTES:
        raise ValueError("The backup database is empty or too large.")
    written = 0
    with bundle.open(member, "r") as source, destination.open("wb") as target:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            written += len(chunk)
            if written > MAX_BACKUP_BYTES:
                raise ValueError("The backup expands beyond the supported size limit.")
            target.write(chunk)


def _database_from_backup(payload: bytes, filename: str, destination: Path) -> dict[str, Any]:
    if not payload:
        raise ValueError("The selected backup file is empty.")
    if len(payload) > MAX_BACKUP_BYTES:
        raise ValueError("The selected backup is larger than 512 MB.")

    if payload.startswith(b"SQLite format 3\x00"):
        destination.write_bytes(payload)
        return {
            "format": "legacy-sqlite-database",
            "format_version": 0,
            "source_filename": filename,
        }

    stream = io.BytesIO(payload)
    if not zipfile.is_zipfile(stream):
        raise ValueError("Choose a Peak Finder .pfbackup file or an older peak_finder.db file.")
    stream.seek(0)
    try:
        with zipfile.ZipFile(stream, "r") as bundle:
            names = set(bundle.namelist())
            if BACKUP_MANIFEST_NAME not in names:
                raise ValueError("This archive is missing the Peak Finder backup manifest.")
            try:
                manifest = json.loads(bundle.read(BACKUP_MANIFEST_NAME).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, KeyError) as exc:
                raise ValueError("The backup manifest is damaged.") from exc
            if manifest.get("format") != BACKUP_FORMAT:
                raise ValueError("This archive is not a Peak Finder portable backup.")
            version = int(manifest.get("format_version") or 0)
            if version > BACKUP_FORMAT_VERSION:
                raise ValueError("This backup was created by a newer incompatible backup format.")
            database_name = str(manifest.get("database_file") or BACKUP_DATABASE_NAME)
            if Path(database_name).name != database_name or database_name not in names:
                raise ValueError("The backup database entry is missing or unsafe.")
            _write_database_member(bundle, bundle.getinfo(database_name), destination)
            return manifest
    except zipfile.BadZipFile as exc:
        raise ValueError("The selected backup archive is damaged.") from exc


def restore_backup(payload: bytes, filename: str = "backup.pfbackup") -> dict[str, Any]:
    current_settings = db.get_settings(include_secret=True)
    temp_root = user_data_dir() / "tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="restore-", dir=temp_root) as folder:
        database = Path(folder) / BACKUP_DATABASE_NAME
        manifest = _database_from_backup(payload, filename, database)
        safety_path = db.restore_database(database)

    restored_settings = db.get_settings(include_secret=True)
    current_secret = str(current_settings.get("osu_client_secret") or "")
    same_account = (
        str(current_settings.get("osu_user_id") or "")
        == str(restored_settings.get("osu_user_id") or "")
        and str(current_settings.get("osu_client_id") or "")
        == str(restored_settings.get("osu_client_id") or "")
    )
    credentials_preserved = False
    if current_secret and same_account and not restored_settings.get("osu_client_secret"):
        db.save_settings({"osu_client_secret": current_secret})
        credentials_preserved = True

    summary = db.portability_summary()

    return {
        "ok": True,
        "source_filename": filename,
        "manifest": manifest,
        "safety_backup_path": str(safety_path) if safety_path.exists() else None,
        "summary": summary,
        "scores": summary["scores"],
        "beatmaps": summary["maps"],
        "difficulty_cache": summary["difficulty_cache_entries"],
        "configured": db.get_settings(include_secret=False)["configured"],
        "credentials_preserved": credentials_preserved,
    }


def data_info() -> dict[str, Any]:
    path = db.DB_PATH
    return {
        "database_path": str(path),
        "data_directory": str(user_data_dir()),
        "database_size_bytes": path.stat().st_size if path.exists() else 0,
        "summary": db.portability_summary(),
        "backup_format_version": BACKUP_FORMAT_VERSION,
        "portable_mode": portable_mode(),
    }


def open_exports_folder() -> dict[str, Any]:
    path = downloads_dir()
    try:
        if sys.platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)], close_fds=True)
        else:
            subprocess.Popen(["xdg-open", str(path)], close_fds=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError(f"Could not open {path}") from exc
    return {"ok": True, "path": str(path)}
