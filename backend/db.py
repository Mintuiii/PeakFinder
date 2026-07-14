"""SQLite storage for settings, scans, beatmaps, scores, and difficulty cache."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from .stable_rank import stable_grade
from .app_paths import database_path, user_data_dir

DB_PATH = database_path()
_LOCK = threading.RLock()
STABLE_ONLY_POLICY_VERSION = 1

DEFAULT_SETTINGS: dict[str, Any] = {
    "osu_client_id": "",
    "osu_client_secret": "",
    "osu_user_id": "",
    "min_star_rating": 9.0,
    "rulesets": ["osu"],
    "ranked_only": True,
    "exclude_no_fail": True,
    "exclude_easy": False,
    "exclude_half_time": False,
    "fast_prefilter": True,
}

_MINIMUM_RESTORE_TABLES = {"settings", "beatmaps"}


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def connection():
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction():
    with _LOCK:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = _columns(conn, table)
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def init_db() -> None:
    with transaction() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key         TEXT PRIMARY KEY,
                value       TEXT NOT NULL,
                updated_at  INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS app_state (
                key         TEXT PRIMARY KEY,
                value       TEXT NOT NULL,
                updated_at  INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS beatmaps (
                beatmap_id          INTEGER PRIMARY KEY,
                beatmapset_id       INTEGER,
                title               TEXT,
                artist              TEXT,
                difficulty_name     TEXT,
                ruleset             TEXT,
                playcount           INTEGER DEFAULT 0,
                ranked_status       TEXT,
                nomod_star_rating   REAL,
                has_pass            INTEGER DEFAULT 0,
                best_score_key      TEXT,
                score_id            TEXT,
                mods                TEXT,
                star_rating         REAL,
                pp                  REAL,
                accuracy            REAL,
                max_combo           INTEGER,
                rank_grade          TEXT,
                score_value         INTEGER,
                ended_at            TEXT,
                cover_url           TEXT,
                source              TEXT,
                last_scanned_at     INTEGER
            );

            CREATE TABLE IF NOT EXISTS scores (
                score_key       TEXT PRIMARY KEY,
                score_id        TEXT,
                beatmap_id      INTEGER NOT NULL,
                user_id         TEXT,
                ruleset         TEXT,
                mods            TEXT NOT NULL,
                mods_key        TEXT NOT NULL,
                star_rating     REAL NOT NULL,
                pp              REAL,
                accuracy        REAL,
                max_combo       INTEGER,
                rank_grade      TEXT,
                rank_source     TEXT,
                statistics_json TEXT,
                score_value     INTEGER,
                ended_at        TEXT,
                source          TEXT NOT NULL DEFAULT 'full',
                manual          INTEGER NOT NULL DEFAULT 0,
                is_stable       INTEGER NOT NULL DEFAULT 0,
                created_at      INTEGER NOT NULL,
                FOREIGN KEY (beatmap_id) REFERENCES beatmaps(beatmap_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_scores_beatmap ON scores(beatmap_id);
            CREATE INDEX IF NOT EXISTS idx_scores_star ON scores(star_rating DESC);
            CREATE INDEX IF NOT EXISTS idx_scores_ended ON scores(ended_at DESC);
            CREATE INDEX IF NOT EXISTS idx_scores_stable ON scores(is_stable, star_rating DESC);

            CREATE TABLE IF NOT EXISTS difficulty_cache (
                beatmap_id      INTEGER NOT NULL,
                ruleset         TEXT NOT NULL,
                mods_key        TEXT NOT NULL,
                star_rating     REAL NOT NULL,
                updated_at      INTEGER NOT NULL,
                PRIMARY KEY (beatmap_id, ruleset, mods_key)
            );

            CREATE TABLE IF NOT EXISTS scan_state (
                id              INTEGER PRIMARY KEY CHECK (id = 1),
                running         INTEGER DEFAULT 0,
                stop_requested  INTEGER DEFAULT 0,
                kind            TEXT,
                phase           TEXT,
                message         TEXT,
                processed       INTEGER DEFAULT 0,
                skipped         INTEGER DEFAULT 0,
                prefiltered     INTEGER DEFAULT 0,
                found           INTEGER DEFAULT 0,
                updated         INTEGER DEFAULT 0,
                api_requests    INTEGER DEFAULT 0,
                total           INTEGER DEFAULT 0,
                current_map     TEXT,
                last_error      TEXT,
                warning         TEXT,
                result_json     TEXT,
                started_at      INTEGER,
                phase_started_at INTEGER,
                phase_processed INTEGER DEFAULT 0,
                phase_total     INTEGER DEFAULT 0,
                eta_seconds     INTEGER,
                work_unit       TEXT,
                finished_at     INTEGER
            );
            """
        )

        # Bring an incomplete local schema up to the current schema.
        _ensure_columns(
            conn,
            "beatmaps",
            {
                "ranked_status": "TEXT",
                "nomod_star_rating": "REAL",
                "best_score_key": "TEXT",
                "score_id": "TEXT",
                "source": "TEXT",
            },
        )
        _ensure_columns(
            conn,
            "scores",
            {
                "is_stable": "INTEGER NOT NULL DEFAULT 0",
                "rank_source": "TEXT",
                "statistics_json": "TEXT",
            },
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_scores_stable ON scores(is_stable, star_rating DESC)")
        _ensure_columns(
            conn,
            "scan_state",
            {
                "kind": "TEXT",
                "phase": "TEXT",
                "message": "TEXT",
                "found": "INTEGER DEFAULT 0",
                "prefiltered": "INTEGER DEFAULT 0",
                "updated": "INTEGER DEFAULT 0",
                "api_requests": "INTEGER DEFAULT 0",
                "warning": "TEXT",
                "result_json": "TEXT",
                "phase_started_at": "INTEGER",
                "phase_processed": "INTEGER DEFAULT 0",
                "phase_total": "INTEGER DEFAULT 0",
                "eta_seconds": "INTEGER",
                "work_unit": "TEXT",
            },
        )

        conn.execute("INSERT OR IGNORE INTO scan_state (id, running) VALUES (1, 0)")

        try:
            env_threshold = float(os.environ.get("MIN_STAR_RATING", "9.0"))
        except (TypeError, ValueError):
            env_threshold = 9.0
        env_defaults = {
            "osu_client_id": os.environ.get("OSU_CLIENT_ID", "").strip(),
            "osu_client_secret": os.environ.get("OSU_CLIENT_SECRET", "").strip(),
            "osu_user_id": os.environ.get("OSU_USER_ID", "").strip(),
            "min_star_rating": env_threshold,
        }
        now = int(time.time())
        for key, default in DEFAULT_SETTINGS.items():
            value = env_defaults.get(key, default)
            if value in (None, "") and default not in (None, ""):
                value = default
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                (key, json.dumps(value), now),
            )

        # Preserve the best rows from the prototype as synthetic score records.
        legacy_rows = conn.execute(
            """
            SELECT * FROM beatmaps
            WHERE has_pass = 1 AND star_rating IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM scores
                  WHERE scores.score_key = COALESCE(
                      beatmaps.best_score_key,
                      'legacy:' || beatmaps.beatmap_id
                  )
              )
            """
        ).fetchall()
        for row in legacy_rows:
            score_key = row["best_score_key"] or f"legacy:{row['beatmap_id']}"
            mods = row["mods"] or "[]"
            try:
                parsed_mods = json.loads(mods)
            except Exception:
                parsed_mods = []
                mods = "[]"
            mods_key = canonical_mods_key(parsed_mods)
            conn.execute(
                """
                INSERT OR IGNORE INTO scores (
                    score_key, score_id, beatmap_id, ruleset, mods, mods_key,
                    star_rating, pp, accuracy, max_combo, rank_grade, score_value,
                    ended_at, source, manual, is_stable, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'migration', 0, 0, ?)
                """,
                (
                    score_key,
                    row["score_id"],
                    row["beatmap_id"],
                    row["ruleset"],
                    mods,
                    mods_key,
                    row["star_rating"],
                    row["pp"],
                    row["accuracy"],
                    row["max_combo"],
                    row["rank_grade"],
                    row["score_value"],
                    row["ended_at"],
                    now,
                ),
            )
            conn.execute(
                "UPDATE beatmaps SET best_score_key = COALESCE(best_score_key, ?) WHERE beatmap_id = ?",
                (score_key, row["beatmap_id"]),
            )

        # Stable-only policy safeguard. Rows without the required legacy marker
        # cannot be verified safely. Keep the expensive difficulty cache, but
        # rebuild the score library when the policy marker is missing.
        policy_row = conn.execute(
            "SELECT value FROM app_state WHERE key='stable_only_policy_version'"
        ).fetchone()
        try:
            policy_version = int(json.loads(policy_row["value"])) if policy_row else 0
        except (TypeError, ValueError, json.JSONDecodeError):
            policy_version = 0
        if policy_version < STABLE_ONLY_POLICY_VERSION:
            conn.execute("DELETE FROM scores")
            conn.execute("DELETE FROM beatmaps")
            for key, value in {
                "first_scan_completed": False,
                "last_full_scan_at": None,
                "last_recent_sync_at": None,
                "needs_full_refresh": False,
                "stable_only_policy_version": STABLE_ONLY_POLICY_VERSION,
            }.items():
                conn.execute(
                    """
                    INSERT INTO app_state (key, value, updated_at) VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                    """,
                    (key, json.dumps(value), now),
                )

        # Defense in depth: no non-stable row may remain visible even if a
        # database was edited or copied from an experimental build.
        invalid_map_ids = [
            row["beatmap_id"]
            for row in conn.execute(
                "SELECT DISTINCT beatmap_id FROM scores WHERE is_stable != 1"
            ).fetchall()
        ]
        if invalid_map_ids:
            conn.execute("DELETE FROM scores WHERE is_stable != 1")
            for beatmap_id in invalid_map_ids:
                _recalculate_peak(conn, int(beatmap_id))

        # API v2 exposes lazer grading even for legacy/stable score rows. Rows
        # Some legacy rows may not retain hit statistics, so osu!/taiko grades
        # cannot be reconstructed exactly. Mark those rows for a cached refresh
        # instead of knowingly showing the wrong client grade. Catch and mania
        # stable grades are accuracy-based and can be repaired immediately.
        legacy_rank_rows = conn.execute(
            """
            SELECT score_key, beatmap_id, ruleset, accuracy, mods, rank_source
            FROM scores WHERE is_stable=1 AND rank_source IS NULL
            """
        ).fetchall()
        affected_rank_maps: set[int] = set()
        for row in legacy_rank_rows:
            try:
                mods = json.loads(row["mods"] or "[]")
            except (TypeError, json.JSONDecodeError):
                mods = []
            grade, source = stable_grade(
                str(row["ruleset"] or "osu"), row["accuracy"], None, mods
            )
            if source:
                conn.execute(
                    "UPDATE scores SET rank_grade=?, rank_source=? WHERE score_key=?",
                    (grade, source, row["score_key"]),
                )
            else:
                conn.execute(
                    "UPDATE scores SET rank_grade=NULL, rank_source='pending-refresh' WHERE score_key=?",
                    (row["score_key"],),
                )
            affected_rank_maps.add(int(row["beatmap_id"]))
        for beatmap_id in affected_rank_maps:
            _recalculate_peak(conn, beatmap_id)


def _validate_database_file(path: Path) -> dict[str, Any]:
    """Validate a stable-only Peak Finder database before it can replace live data."""
    if not path.is_file():
        raise ValueError("The selected backup does not contain a database file.")
    try:
        with path.open("rb") as handle:
            if handle.read(16) != b"SQLite format 3\x00":
                raise ValueError("The selected file is not a readable SQLite database.")
        with sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            check = conn.execute("PRAGMA quick_check").fetchone()
            if not check or str(check[0]).lower() != "ok":
                raise ValueError("The selected database failed SQLite validation.")
            tables = {
                str(row["name"])
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            required = {
                "settings", "app_state", "beatmaps", "scores",
                "difficulty_cache", "scan_state",
            }
            missing = sorted(required - tables)
            if missing:
                raise ValueError(
                    "This is not a compatible Peak Finder database; missing "
                    + ", ".join(missing)
                    + "."
                )

            score_columns = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(scores)").fetchall()
            }
            if "is_stable" not in score_columns:
                raise ValueError("This backup predates stable-only score verification.")
            unverified = int(
                conn.execute("SELECT COUNT(*) FROM scores WHERE is_stable != 1").fetchone()[0]
            )
            if unverified:
                raise ValueError(
                    "This backup contains unverified or lazer scores and cannot be restored."
                )

            policy_row = conn.execute(
                "SELECT value FROM app_state WHERE key='stable_only_policy_version'"
            ).fetchone()
            try:
                policy_version = int(json.loads(policy_row["value"])) if policy_row else 0
            except (TypeError, ValueError, json.JSONDecodeError):
                policy_version = 0
            if policy_version < STABLE_ONLY_POLICY_VERSION:
                raise ValueError("This backup is not compatible with the stable-only policy.")

            return {
                "beatmaps": int(conn.execute("SELECT COUNT(*) FROM beatmaps").fetchone()[0]),
                "scores": int(conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0]),
                "difficulty_cache": int(
                    conn.execute("SELECT COUNT(*) FROM difficulty_cache").fetchone()[0]
                ),
            }
    except sqlite3.Error as exc:
        raise ValueError("The selected file is not a readable SQLite database.") from exc

def backup_database(destination: str | os.PathLike[str]) -> Path:
    """Write a transactionally consistent database snapshot."""
    destination_path = Path(destination)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination_path.with_name(f".{destination_path.name}.partial")
    temporary.unlink(missing_ok=True)

    with _LOCK:
        try:
            with _connect() as source, sqlite3.connect(temporary) as target:
                source.backup(target)
                check = target.execute("PRAGMA quick_check").fetchone()
                if not check or str(check[0]).lower() != "ok":
                    raise RuntimeError("The database snapshot failed validation.")
            os.replace(temporary, destination_path)
        finally:
            temporary.unlink(missing_ok=True)
    return destination_path


def restore_database(source: str | os.PathLike[str]) -> Path:
    """Replace the live database and keep an automatic pre-restore snapshot."""
    source_path = Path(source)
    _validate_database_file(source_path)

    backup_dir = user_data_dir() / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    safety_path = backup_dir / f"before-restore-{stamp}.db"
    staged = DB_PATH.parent / ".peak_finder.restore.db"
    staged.unlink(missing_ok=True)

    with _LOCK:
        if DB_PATH.exists():
            backup_database(safety_path)

        try:
            shutil.copy2(source_path, staged)
            _validate_database_file(staged)

            if DB_PATH.exists():
                try:
                    with _connect() as current:
                        current.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                except sqlite3.Error:
                    # The safety snapshot above is authoritative if checkpointing fails.
                    pass

            for sidecar in (Path(f"{DB_PATH}-wal"), Path(f"{DB_PATH}-shm")):
                sidecar.unlink(missing_ok=True)
            os.replace(staged, DB_PATH)

            init_db()
            recover_interrupted_scan()
            _validate_database_file(DB_PATH)
        except Exception:
            staged.unlink(missing_ok=True)
            if safety_path.exists():
                shutil.copy2(safety_path, staged)
                os.replace(staged, DB_PATH)
                init_db()
                recover_interrupted_scan()
            raise
        finally:
            staged.unlink(missing_ok=True)

    return safety_path


def portability_summary() -> dict[str, Any]:
    """Small, non-secret summary used in portable-backup manifests."""
    with connection() as conn:
        tables = {
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        maps = conn.execute("SELECT COUNT(*) FROM beatmaps").fetchone()[0] if "beatmaps" in tables else 0
        scores = conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0] if "scores" in tables else 0
        difficulties = (
            conn.execute("SELECT COUNT(*) FROM difficulty_cache").fetchone()[0]
            if "difficulty_cache" in tables
            else 0
        )
    settings = get_settings(include_secret=False)
    return {
        "maps": int(maps or 0),
        "scores": int(scores or 0),
        "difficulty_cache_entries": int(difficulties or 0),
        "osu_user_id": str(settings.get("osu_user_id") or ""),
        "configured": bool(settings.get("configured")),
        "first_scan_completed": first_scan_completed(),
    }


def canonical_mods_key(mods: Any) -> str:
    return json.dumps(mods or [], sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _json_value(value: str | None, default: Any = None) -> Any:
    if value is None:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


# ---- settings and app state -----------------------------------------------

def get_settings(include_secret: bool = True) -> dict[str, Any]:
    with connection() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    values = dict(DEFAULT_SETTINGS)
    values.update({row["key"]: _json_value(row["value"]) for row in rows})
    raw_threshold = values.get("min_star_rating")
    values["min_star_rating"] = float(9.0 if raw_threshold in (None, "") else raw_threshold)
    values["rulesets"] = values.get("rulesets") or ["osu"]
    values["configured"] = bool(
        str(values.get("osu_client_id") or "").strip()
        and str(values.get("osu_client_secret") or "").strip()
        and str(values.get("osu_user_id") or "").strip()
    )
    if not include_secret:
        values["client_secret_set"] = bool(str(values.get("osu_client_secret") or "").strip())
        values.pop("osu_client_secret", None)
    return values


def save_settings(values: dict[str, Any]) -> dict[str, Any]:
    allowed = set(DEFAULT_SETTINGS)
    now = int(time.time())
    with transaction() as conn:
        for key, value in values.items():
            if key not in allowed or value is None:
                continue
            if key == "osu_client_secret" and value == "":
                continue
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, json.dumps(value), now),
            )
    return get_settings(include_secret=False)


def get_state(key: str, default: Any = None) -> Any:
    with connection() as conn:
        row = conn.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
    return _json_value(row["value"], default) if row else default


def set_state(key: str, value: Any) -> None:
    with transaction() as conn:
        conn.execute(
            """
            INSERT INTO app_state (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
            """,
            (key, json.dumps(value), int(time.time())),
        )


def first_scan_completed() -> bool:
    return bool(get_state("first_scan_completed", False))


def public_app_state() -> dict[str, Any]:
    return {
        "first_scan_completed": first_scan_completed(),
        "last_full_scan_at": get_state("last_full_scan_at"),
        "last_recent_sync_at": get_state("last_recent_sync_at"),
        "profile": get_state("profile"),
        "database_path": str(DB_PATH),
        "stable_only": True,
        "stable_proof": "legacy_score_id",
        "classic_marker": "CL",
        "history_prefilter_floor": float(get_state("history_prefilter_floor", 0.0) or 0.0),
        "history_prefilter_enabled": bool(get_state("history_prefilter_enabled", False)),
    }


# ---- scan state ------------------------------------------------------------

def recover_interrupted_scan() -> None:
    state = get_scan_state()
    if state.get("running"):
        finish_scan(error="The previous scan was interrupted. Your saved results are still safe.")


def begin_scan(kind: str, phase: str = "Starting", total: int = 0) -> None:
    with transaction() as conn:
        conn.execute(
            """
            UPDATE scan_state SET
                running=1, stop_requested=0, kind=?, phase=?, message=NULL,
                processed=0, skipped=0, prefiltered=0, found=0, updated=0, api_requests=0,
                total=?, current_map=NULL, last_error=NULL, warning=NULL,
                result_json=NULL, started_at=?, phase_started_at=?,
                phase_processed=0, phase_total=?, eta_seconds=NULL, work_unit=NULL,
                finished_at=NULL
            WHERE id=1
            """,
            (kind, phase, total, int(time.time()), int(time.time()), total),
        )


def update_scan_progress(**values: Any) -> None:
    allowed = {
        "kind", "phase", "message", "processed", "skipped", "prefiltered", "found", "updated",
        "api_requests", "total", "current_map", "warning", "phase_started_at",
        "phase_processed", "phase_total", "eta_seconds", "work_unit",
    }
    fields: list[str] = []
    params: list[Any] = []
    for key, value in values.items():
        if key in allowed:
            fields.append(f"{key}=?")
            params.append(value)
    if not fields:
        return
    with transaction() as conn:
        conn.execute(f"UPDATE scan_state SET {', '.join(fields)} WHERE id=1", params)


def bump_api_requests() -> None:
    with transaction() as conn:
        conn.execute("UPDATE scan_state SET api_requests=api_requests+1 WHERE id=1")


def finish_scan(error: str | None = None, result: dict[str, Any] | None = None,
                warning: str | None = None) -> None:
    with transaction() as conn:
        conn.execute(
            """
            UPDATE scan_state SET running=0, stop_requested=0, phase=?,
                current_map=NULL, finished_at=?, last_error=?, warning=?, result_json=?,
                eta_seconds=0
            WHERE id=1
            """,
            (
                "Failed" if error else "Complete",
                int(time.time()),
                error,
                warning,
                json.dumps(result) if result is not None else None,
            ),
        )


def get_scan_state() -> dict[str, Any]:
    with connection() as conn:
        row = conn.execute("SELECT * FROM scan_state WHERE id=1").fetchone()
    data = dict(row) if row else {"running": 0}
    data["running"] = bool(data.get("running"))
    data["stop_requested"] = bool(data.get("stop_requested"))
    data["result"] = _json_value(data.pop("result_json", None))
    return data


def request_stop() -> None:
    with transaction() as conn:
        conn.execute("UPDATE scan_state SET stop_requested=1, message='Stopping safely...' WHERE id=1")


def should_stop() -> bool:
    with connection() as conn:
        row = conn.execute("SELECT stop_requested FROM scan_state WHERE id=1").fetchone()
    return bool(row and row["stop_requested"])


# ---- beatmaps and scores ---------------------------------------------------

_BEATMAP_UPSERT_SQL = """
    INSERT INTO beatmaps (
        beatmap_id, beatmapset_id, title, artist, difficulty_name,
        ruleset, playcount, ranked_status, nomod_star_rating,
        cover_url, last_scanned_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(beatmap_id) DO UPDATE SET
        beatmapset_id=COALESCE(excluded.beatmapset_id, beatmaps.beatmapset_id),
        title=COALESCE(NULLIF(excluded.title, ''), beatmaps.title),
        artist=COALESCE(NULLIF(excluded.artist, ''), beatmaps.artist),
        difficulty_name=COALESCE(NULLIF(excluded.difficulty_name, ''), beatmaps.difficulty_name),
        ruleset=COALESCE(excluded.ruleset, beatmaps.ruleset),
        playcount=COALESCE(excluded.playcount, beatmaps.playcount),
        ranked_status=COALESCE(excluded.ranked_status, beatmaps.ranked_status),
        nomod_star_rating=COALESCE(excluded.nomod_star_rating, beatmaps.nomod_star_rating),
        cover_url=COALESCE(excluded.cover_url, beatmaps.cover_url),
        last_scanned_at=COALESCE(excluded.last_scanned_at, beatmaps.last_scanned_at)
"""


def _beatmap_values(meta: dict[str, Any]) -> tuple[Any, ...]:
    if not meta.get("beatmap_id"):
        raise ValueError("beatmap_id is required")
    return (
        meta.get("beatmap_id"), meta.get("beatmapset_id"), meta.get("title"),
        meta.get("artist"), meta.get("difficulty_name"), meta.get("ruleset"),
        meta.get("playcount"), meta.get("ranked_status"),
        meta.get("nomod_star_rating"), meta.get("cover_url"),
        meta.get("last_scanned_at"),
    )


def upsert_beatmap(meta: dict[str, Any]) -> None:
    with transaction() as conn:
        conn.execute(_BEATMAP_UPSERT_SQL, _beatmap_values(meta))


def upsert_beatmaps(metas: Iterable[dict[str, Any]]) -> None:
    """Insert discovery metadata in one transaction instead of one DB open per map."""
    values = [_beatmap_values(meta) for meta in metas]
    if not values:
        return
    with transaction() as conn:
        conn.executemany(_BEATMAP_UPSERT_SQL, values)


def get_cached_playcounts() -> dict[int, int]:
    """Return every completed map checkpoint with a single SQLite query."""
    with connection() as conn:
        rows = conn.execute(
            "SELECT beatmap_id, playcount FROM beatmaps WHERE last_scanned_at IS NOT NULL"
        ).fetchall()
    return {int(row["beatmap_id"]): int(row["playcount"] or 0) for row in rows}


def get_difficulties_for_mods_key(mods_key: str) -> dict[tuple[int, str], float]:
    """Bulk-load cached difficulty values used by the scan prefilter."""
    with connection() as conn:
        rows = conn.execute(
            "SELECT beatmap_id, ruleset, star_rating FROM difficulty_cache WHERE mods_key=?",
            (mods_key,),
        ).fetchall()
    return {
        (int(row["beatmap_id"]), str(row["ruleset"])): float(row["star_rating"])
        for row in rows
    }

def get_cached_playcount(beatmap_id: int) -> int | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT playcount FROM beatmaps WHERE beatmap_id=? AND last_scanned_at IS NOT NULL",
            (beatmap_id,),
        ).fetchone()
    return row["playcount"] if row else None


def mark_beatmap_scanned(beatmap_id: int, playcount: int | None = None) -> None:
    with transaction() as conn:
        if playcount is None:
            conn.execute(
                "UPDATE beatmaps SET last_scanned_at=? WHERE beatmap_id=?",
                (int(time.time()), beatmap_id),
            )
        else:
            conn.execute(
                "UPDATE beatmaps SET playcount=?, last_scanned_at=? WHERE beatmap_id=?",
                (playcount, int(time.time()), beatmap_id),
            )

def mark_beatmaps_scanned(rows: Iterable[tuple[int, int]]) -> None:
    """Checkpoint several locally skipped maps in one transaction."""
    values = [(int(playcount), int(time.time()), int(beatmap_id)) for beatmap_id, playcount in rows]
    if not values:
        return
    with transaction() as conn:
        conn.executemany(
            "UPDATE beatmaps SET playcount=?, last_scanned_at=? WHERE beatmap_id=?",
            values,
        )



def _insert_score(conn: sqlite3.Connection, record: dict[str, Any]) -> None:
    if not bool(record.get("is_stable")):
        raise ValueError("Peak Finder only stores verified osu!stable scores")
    conn.execute(
        """
        INSERT INTO scores (
            score_key, score_id, beatmap_id, user_id, ruleset, mods, mods_key,
            star_rating, pp, accuracy, max_combo, rank_grade, rank_source,
            statistics_json, score_value, ended_at, source, manual, is_stable, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(score_key) DO UPDATE SET
            score_id=COALESCE(excluded.score_id, scores.score_id),
            beatmap_id=excluded.beatmap_id,
            user_id=COALESCE(excluded.user_id, scores.user_id),
            ruleset=excluded.ruleset,
            mods=excluded.mods,
            mods_key=excluded.mods_key,
            star_rating=excluded.star_rating,
            pp=excluded.pp,
            accuracy=excluded.accuracy,
            max_combo=excluded.max_combo,
            rank_grade=excluded.rank_grade,
            rank_source=excluded.rank_source,
            statistics_json=excluded.statistics_json,
            score_value=excluded.score_value,
            ended_at=excluded.ended_at,
            source=excluded.source,
            manual=MAX(scores.manual, excluded.manual),
            is_stable=excluded.is_stable
        """,
        (
            record["score_key"], record.get("score_id"), record["beatmap_id"],
            record.get("user_id"), record.get("ruleset"), json.dumps(record.get("mods") or []),
            record.get("mods_key") or canonical_mods_key(record.get("mods")),
            float(record["star_rating"]), record.get("pp"), record.get("accuracy"),
            record.get("max_combo"), record.get("rank_grade"), record.get("rank_source"),
            json.dumps(record.get("statistics") or {}, separators=(",", ":")),
            record.get("score_value"), record.get("ended_at"), record.get("source") or "full",
            1 if record.get("manual") else 0, 1, int(time.time()),
        ),
    )


def _recalculate_peak(conn: sqlite3.Connection, beatmap_id: int) -> None:
    best = conn.execute(
        """
        SELECT * FROM scores WHERE beatmap_id=? AND is_stable=1
        ORDER BY star_rating DESC, COALESCE(score_value, 0) DESC,
                 COALESCE(ended_at, '') DESC LIMIT 1
        """,
        (beatmap_id,),
    ).fetchone()
    if not best:
        conn.execute(
            """
            UPDATE beatmaps SET has_pass=0, best_score_key=NULL, score_id=NULL,
                mods=NULL, star_rating=NULL, pp=NULL, accuracy=NULL,
                max_combo=NULL, rank_grade=NULL, score_value=NULL, ended_at=NULL,
                source=NULL WHERE beatmap_id=?
            """,
            (beatmap_id,),
        )
        return
    conn.execute(
        """
        UPDATE beatmaps SET has_pass=1, best_score_key=?, score_id=?, mods=?,
            star_rating=?, pp=?, accuracy=?, max_combo=?, rank_grade=?,
            score_value=?, ended_at=?, source=? WHERE beatmap_id=?
        """,
        (
            best["score_key"], best["score_id"], best["mods"], best["star_rating"],
            best["pp"], best["accuracy"], best["max_combo"], best["rank_grade"],
            best["score_value"], best["ended_at"], best["source"], beatmap_id,
        ),
    )


def replace_auto_scores_for_beatmap(beatmap_id: int, records: Iterable[dict[str, Any]]) -> None:
    with transaction() as conn:
        conn.execute("DELETE FROM scores WHERE beatmap_id=? AND manual=0", (beatmap_id,))
        for record in records:
            _insert_score(conn, record)
        _recalculate_peak(conn, beatmap_id)


def replace_auto_scores_for_beatmap_ruleset(
    beatmap_id: int,
    ruleset: str,
    records: Iterable[dict[str, Any]],
) -> None:
    """Refresh one mode without erasing another mode or manual backfills."""
    with transaction() as conn:
        conn.execute(
            "DELETE FROM scores WHERE beatmap_id=? AND ruleset=? AND manual=0",
            (beatmap_id, ruleset),
        )
        for record in records:
            if str(record.get("ruleset") or "") != str(ruleset):
                raise ValueError("Score ruleset does not match refresh ruleset")
            _insert_score(conn, record)
        _recalculate_peak(conn, beatmap_id)


def clear_auto_scores_for_beatmap_rulesets(rows: Iterable[tuple[int, str]]) -> None:
    """Bulk-clear exact no-pass mode results while preserving manual backfills."""
    pairs = sorted({(int(beatmap_id), str(ruleset)) for beatmap_id, ruleset in rows})
    if not pairs:
        return
    affected = sorted({beatmap_id for beatmap_id, _ruleset in pairs})
    with transaction() as conn:
        conn.executemany(
            "DELETE FROM scores WHERE beatmap_id=? AND ruleset=? AND manual=0",
            pairs,
        )
        for beatmap_id in affected:
            _recalculate_peak(conn, beatmap_id)


def clear_scores_outside_rulesets(beatmap_id: int, rulesets: Iterable[str]) -> None:
    """Remove rows that no longer belong to the configured mode scope."""
    allowed = [str(value) for value in rulesets]
    with transaction() as conn:
        if not allowed:
            conn.execute("DELETE FROM scores WHERE beatmap_id=?", (beatmap_id,))
        else:
            placeholders = ",".join("?" for _ in allowed)
            conn.execute(
                f"DELETE FROM scores WHERE beatmap_id=? AND ruleset NOT IN ({placeholders})",
                (beatmap_id, *allowed),
            )
        _recalculate_peak(conn, beatmap_id)


def clear_scores_outside_rulesets_global(rulesets: Iterable[str]) -> int:
    """Apply a narrowed mode selection immediately without an API rescan."""
    allowed = sorted({str(value) for value in rulesets})
    with transaction() as conn:
        if allowed:
            placeholders = ",".join("?" for _ in allowed)
            affected = [
                int(row["beatmap_id"])
                for row in conn.execute(
                    f"SELECT DISTINCT beatmap_id FROM scores WHERE ruleset NOT IN ({placeholders})",
                    allowed,
                ).fetchall()
            ]
            conn.execute(
                f"DELETE FROM scores WHERE ruleset NOT IN ({placeholders})",
                allowed,
            )
        else:
            affected = [
                int(row["beatmap_id"])
                for row in conn.execute("SELECT DISTINCT beatmap_id FROM scores").fetchall()
            ]
            conn.execute("DELETE FROM scores")
        for beatmap_id in affected:
            _recalculate_peak(conn, beatmap_id)
    return len(affected)


def clear_scores_with_mods(acronyms: Iterable[str]) -> int:
    """Remove saved rows containing any excluded gameplay mod.

    This deliberately parses JSON in Python rather than depending on SQLite's
    optional JSON1 extension, keeping portable builds predictable.
    """
    blocked = {str(value).upper() for value in acronyms if str(value).strip()}
    if not blocked:
        return 0
    with transaction() as conn:
        rows = conn.execute(
            "SELECT score_key, beatmap_id, mods FROM scores WHERE is_stable=1"
        ).fetchall()
        delete_keys: list[str] = []
        affected: set[int] = set()
        for row in rows:
            try:
                mods = json.loads(row["mods"] or "[]")
            except (TypeError, json.JSONDecodeError):
                mods = []
            values = {
                str(mod if isinstance(mod, str) else mod.get("acronym") or "").upper()
                for mod in mods
            }
            if values & blocked:
                delete_keys.append(str(row["score_key"]))
                affected.add(int(row["beatmap_id"]))
        if delete_keys:
            conn.executemany(
                "DELETE FROM scores WHERE score_key=?",
                [(value,) for value in delete_keys],
            )
            for beatmap_id in affected:
                _recalculate_peak(conn, beatmap_id)
    return len(delete_keys)


def clear_scores_for_beatmap(beatmap_id: int, *, include_manual: bool = True) -> None:
    """Remove saved scores that no longer belong in the active library rules."""
    with transaction() as conn:
        if include_manual:
            conn.execute("DELETE FROM scores WHERE beatmap_id=?", (beatmap_id,))
        else:
            conn.execute("DELETE FROM scores WHERE beatmap_id=? AND manual=0", (beatmap_id,))
        _recalculate_peak(conn, beatmap_id)

def clear_scores_for_beatmaps(beatmap_ids: Iterable[int]) -> None:
    """Bulk-clear maps excluded by mode/ranking rules during scan planning."""
    ids = sorted({int(value) for value in beatmap_ids})
    if not ids:
        return
    with transaction() as conn:
        for start in range(0, len(ids), 800):
            chunk = ids[start:start + 800]
            placeholders = ",".join("?" for _ in chunk)
            conn.execute(f"DELETE FROM scores WHERE beatmap_id IN ({placeholders})", chunk)
            conn.execute(
                f"""
                UPDATE beatmaps SET has_pass=0, best_score_key=NULL, score_id=NULL,
                    mods=NULL, star_rating=NULL, pp=NULL, accuracy=NULL,
                    max_combo=NULL, rank_grade=NULL, score_value=NULL,
                    ended_at=NULL, source=NULL
                WHERE beatmap_id IN ({placeholders})
                """,
                chunk,
            )



def upsert_score(record: dict[str, Any]) -> None:
    with transaction() as conn:
        _insert_score(conn, record)
        _recalculate_peak(conn, int(record["beatmap_id"]))


def score_exists(score_key: str) -> bool:
    with connection() as conn:
        row = conn.execute("SELECT 1 FROM scores WHERE score_key=?", (score_key,)).fetchone()
    return bool(row)


def get_difficulty(beatmap_id: int, ruleset: str, mods_key: str) -> float | None:
    with connection() as conn:
        row = conn.execute(
            """
            SELECT star_rating FROM difficulty_cache
            WHERE beatmap_id=? AND ruleset=? AND mods_key=?
            """,
            (beatmap_id, ruleset or "", mods_key),
        ).fetchone()
    return float(row["star_rating"]) if row else None


def set_difficulty(beatmap_id: int, ruleset: str, mods_key: str, star_rating: float) -> None:
    with transaction() as conn:
        conn.execute(
            """
            INSERT INTO difficulty_cache (beatmap_id, ruleset, mods_key, star_rating, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(beatmap_id, ruleset, mods_key) DO UPDATE SET
                star_rating=excluded.star_rating, updated_at=excluded.updated_at
            """,
            (beatmap_id, ruleset or "", mods_key, float(star_rating), int(time.time())),
        )


def reset_library(keep_difficulty_cache: bool = True) -> None:
    with transaction() as conn:
        conn.execute("DELETE FROM scores")
        conn.execute("DELETE FROM beatmaps")
        if not keep_difficulty_cache:
            conn.execute("DELETE FROM difficulty_cache")
    set_state("first_scan_completed", False)
    set_state("last_full_scan_at", None)
    set_state("last_recent_sync_at", None)
    set_state("history_prefilter_floor", 0.0)
    set_state("history_prefilter_enabled", False)


def _decode_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if not row:
        return None
    data = dict(row)
    data["mods"] = _json_value(data.get("mods"), [])
    if "statistics_json" in data:
        data["statistics"] = _json_value(data.pop("statistics_json", None), {})
    if "manual" in data:
        data["manual"] = bool(data["manual"])
    if "is_peak" in data:
        data["is_peak"] = bool(data["is_peak"])
    if "is_stable" in data:
        data["is_stable"] = bool(data["is_stable"])
    return data


def all_passes(min_star_rating: float, view: str = "peaks") -> list[dict[str, Any]]:
    with connection() as conn:
        if view == "all":
            rows = conn.execute(
                """
                SELECT
                    s.score_key, s.score_id, s.beatmap_id, b.beatmapset_id,
                    b.title, b.artist, b.difficulty_name, s.ruleset,
                    b.playcount, b.nomod_star_rating, s.mods, s.star_rating,
                    s.pp, s.accuracy, s.max_combo, s.rank_grade, s.rank_source,
                    s.statistics_json, s.score_value, s.ended_at, b.cover_url,
                    s.source, s.manual, s.is_stable,
                    CASE WHEN s.score_key=b.best_score_key THEN 1 ELSE 0 END AS is_peak
                FROM scores s JOIN beatmaps b ON b.beatmap_id=s.beatmap_id
                WHERE s.is_stable=1 AND s.star_rating >= ?
                ORDER BY s.ended_at DESC, s.star_rating DESC
                """,
                (min_star_rating,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT
                    s.score_key, s.score_id, b.beatmap_id, b.beatmapset_id,
                    b.title, b.artist, b.difficulty_name, s.ruleset,
                    b.playcount, b.nomod_star_rating, s.mods, s.star_rating,
                    s.pp, s.accuracy, s.max_combo, s.rank_grade, s.rank_source,
                    s.statistics_json, s.score_value, s.ended_at, b.cover_url,
                    s.source, s.manual, s.is_stable,
                    1 AS is_peak
                FROM beatmaps b
                JOIN scores s ON s.score_key=b.best_score_key
                WHERE b.has_pass=1 AND s.is_stable=1 AND s.star_rating >= ?
                ORDER BY s.star_rating DESC, s.ended_at DESC
                """,
                (min_star_rating,),
            ).fetchall()
    return [_decode_row(row) for row in rows if row is not None]  # type: ignore[list-item]


def summary(min_star_rating: float) -> dict[str, Any]:
    with connection() as conn:
        maps_scanned = conn.execute("SELECT COUNT(*) c FROM beatmaps").fetchone()["c"]
        unique_maps = conn.execute(
            "SELECT COUNT(*) c FROM beatmaps WHERE has_pass=1 AND star_rating>=?",
            (min_star_rating,),
        ).fetchone()["c"]
        score_row = conn.execute(
            """
            SELECT COUNT(*) c, AVG(star_rating) avg_sr,
                   SUM(CASE WHEN manual=1 THEN 1 ELSE 0 END) manual_count
            FROM scores WHERE is_stable=1 AND star_rating>=?
            """,
            (min_star_rating,),
        ).fetchone()
        top = conn.execute(
            """
            SELECT
                s.score_key, s.score_id, b.beatmap_id, b.beatmapset_id,
                b.title, b.artist, b.difficulty_name, s.ruleset,
                b.playcount, b.ranked_status, b.nomod_star_rating,
                s.mods, s.star_rating, s.pp, s.accuracy, s.max_combo,
                s.rank_grade, s.rank_source, s.statistics_json, s.score_value,
                s.ended_at, b.cover_url, s.source, s.manual, s.is_stable, 1 AS is_peak
            FROM beatmaps b
            JOIN scores s ON s.score_key=b.best_score_key
            WHERE b.has_pass=1 AND s.is_stable=1 AND s.star_rating>=?
            ORDER BY s.star_rating DESC, s.ended_at DESC LIMIT 1
            """,
            (min_star_rating,),
        ).fetchone()
        pending_ranks = conn.execute(
            """
            SELECT COUNT(*) c FROM scores
            WHERE is_stable=1 AND (rank_source IS NULL OR rank_source NOT LIKE 'stable-%')
            """
        ).fetchone()["c"]
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        recent_30 = conn.execute(
            "SELECT COUNT(*) c FROM scores WHERE is_stable=1 AND star_rating>=? AND datetime(ended_at)>=datetime(?)",
            (min_star_rating, cutoff),
        ).fetchone()["c"]

    return {
        "maps_scanned": maps_scanned,
        "unique_maps": unique_maps,
        "qualifying_scores": score_row["c"] or 0,
        "average_star_rating": float(score_row["avg_sr"]) if score_row["avg_sr"] is not None else None,
        "manual_scores": score_row["manual_count"] or 0,
        "stable_rank_pending": int(pending_ranks or 0),
        "recent_30_days": recent_30,
        "top_pass": _decode_row(top),
        **public_app_state(),
    }
