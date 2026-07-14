"""FastAPI application for the standalone Peak Finder UI."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db, portability, scanner
from .app_paths import frontend_dist
from .osu_client import OsuApiError, RULESETS

load_dotenv(Path(__file__).resolve().parent / ".env")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("peak-finder")

db.init_db()
db.recover_interrupted_scan()

app = FastAPI(title="Peak Finder", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

_scan_task: asyncio.Task[None] | None = None


class ScanRequest(BaseModel):
    kind: Literal["auto", "recent", "full", "rebuild"] = "auto"
    force: bool = False


class SettingsPayload(BaseModel):
    osu_client_id: str | None = None
    osu_client_secret: str | None = None
    osu_user_id: str | None = None
    min_star_rating: float | None = Field(default=None, ge=0, le=20)
    rulesets: list[Literal["osu", "taiko", "fruits", "mania"]] | None = None
    ranked_only: bool | None = None
    exclude_no_fail: bool | None = None
    exclude_easy: bool | None = None
    exclude_half_time: bool | None = None
    fast_prefilter: bool | None = None


class ScoreImportRequest(BaseModel):
    value: str = Field(min_length=1, max_length=300)
    ruleset: Literal["osu", "taiko", "fruits", "mania"] | None = None


class ResetRequest(BaseModel):
    confirm: bool = False
    clear_difficulty_cache: bool = False


class CsvExportRequest(BaseModel):
    view: Literal["peaks", "all"] = "peaks"


class HtmlExportRequest(BaseModel):
    content: str = Field(min_length=1, max_length=32 * 1024 * 1024)
    rows: int = Field(default=0, ge=0)


def _validated_settings(payload: SettingsPayload) -> dict[str, Any]:
    values = payload.model_dump(exclude_none=True)
    for key in ("osu_client_id", "osu_client_secret", "osu_user_id"):
        if key in values:
            values[key] = str(values[key]).strip()
    if "osu_client_id" in values and values["osu_client_id"] and not values["osu_client_id"].isdigit():
        raise HTTPException(status_code=400, detail="The osu! client ID should contain numbers only.")
    if "osu_user_id" in values and values["osu_user_id"] and not values["osu_user_id"].isdigit():
        raise HTTPException(status_code=400, detail="The osu! user ID should contain numbers only.")
    if "rulesets" in values:
        values["rulesets"] = [mode for mode in values["rulesets"] if mode in RULESETS]
        if not values["rulesets"]:
            raise HTTPException(status_code=400, detail="Select at least one game mode.")
    return values


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "version": app.version,
        "stable_only": True,
        "stable_proof": "legacy_score_id",
        "classic_marker": "CL",
        "stable_pass_index": True,
        "fast_history_prefilter": True,
        "stable_grades": True,
        "portable_exe_build": True,
    }


@app.get("/api/app")
async def app_state() -> dict[str, Any]:
    settings = db.get_settings(include_secret=False)
    threshold = float(settings["min_star_rating"])
    return {
        "settings": settings,
        "summary": db.summary(threshold),
        "scan": db.get_scan_state(),
        "state": db.public_app_state(),
        "data": portability.data_info(),
        "needs_full_refresh": bool(db.get_state("needs_full_refresh", False)),
    }


@app.get("/api/settings")
async def get_settings() -> dict[str, Any]:
    return db.get_settings(include_secret=False)


@app.put("/api/settings")
async def update_settings(payload: SettingsPayload) -> dict[str, Any]:
    old = db.get_settings(include_secret=True)
    values = _validated_settings(payload)
    saved = db.save_settings(values)

    old_user = str(old.get("osu_user_id") or "")
    new_user = str(saved.get("osu_user_id") or "")
    if old_user and new_user and old_user != new_user:
        db.reset_library(keep_difficulty_cache=False)
        db.set_state("profile", None)
        db.set_state("needs_full_refresh", False)
    else:
        old_modes = set(old.get("rulesets") or [])
        new_modes = set(saved.get("rulesets") or [])
        added_modes = new_modes - old_modes
        removed_modes = old_modes - new_modes
        if removed_modes:
            # Removing a mode can be applied entirely to the local library;
            # only adding a mode requires historical API work.
            db.clear_scores_outside_rulesets_global(new_modes)
        exclusion_keys = {
            "exclude_no_fail": "NF",
            "exclude_easy": "EZ",
            "exclude_half_time": "HT",
        }
        newly_excluded: set[str] = set()
        newly_included = False
        for key, acronym in exclusion_keys.items():
            old_value = bool(old.get(key, key == "exclude_no_fail"))
            new_value = bool(saved.get(key, key == "exclude_no_fail"))
            if not old_value and new_value:
                newly_excluded.add(acronym)
            elif old_value and not new_value:
                # Previously excluded rows were never stored, so enabling them
                # requires one cached full-history refresh.
                newly_included = True
        if newly_excluded:
            db.clear_scores_with_mods(newly_excluded)

        ingestion_rules_changed = (
            bool(added_modes)
            or bool(old.get("ranked_only", True)) != bool(saved.get("ranked_only", True))
            or newly_included
        )
        old_threshold = float(old.get("min_star_rating") or 0)
        new_threshold = float(saved.get("min_star_rating") or 0)
        history_was_prefiltered = bool(
            db.get_state(
                "history_prefilter_enabled",
                old.get("fast_prefilter", True),
            )
        )
        try:
            history_prefilter_floor = float(
                db.get_state("history_prefilter_floor", 0.0) or 0.0
            )
        except (TypeError, ValueError):
            history_prefilter_floor = 0.0
        new_prefilter_floor = scanner.prefilter_floor(new_threshold)
        threshold_reveals_skipped_maps = (
            db.first_scan_completed()
            and history_was_prefiltered
            and history_prefilter_floor > 0
            and new_prefilter_floor < history_prefilter_floor
        )
        exhaustive_mode_enabled = (
            db.first_scan_completed()
            and history_was_prefiltered
            and history_prefilter_floor > 0
            and not bool(saved.get("fast_prefilter", True))
        )
        if ingestion_rules_changed or threshold_reveals_skipped_maps or exhaustive_mode_enabled:
            db.set_state("needs_full_refresh", True)

    return saved


@app.post("/api/settings/test")
async def test_settings(payload: SettingsPayload) -> dict[str, Any]:
    overrides = _validated_settings(payload)
    try:
        profile = await scanner.test_connection(overrides)
    except OsuApiError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.set_state("profile", profile)
    return {"ok": True, "profile": profile}


@app.post("/api/scan/start")
async def start_scan(request: ScanRequest) -> dict[str, Any]:
    global _scan_task
    settings = db.get_settings(include_secret=True)
    if not settings.get("configured"):
        raise HTTPException(status_code=400, detail="Complete the one-time setup before scanning.")

    if db.get_scan_state().get("running") or (_scan_task and not _scan_task.done()):
        return {"status": "already_running", "scan": db.get_scan_state()}

    kind = request.kind
    if kind == "auto":
        kind = "recent" if db.first_scan_completed() else "full"
    if kind == "recent" and not db.first_scan_completed():
        kind = "full"

    force = bool(
        request.force
        or (
            kind == "full"
            and (
                db.first_scan_completed()
                or bool(db.get_state("needs_full_refresh", False))
            )
        )
    )
    db.begin_scan(kind, phase="Starting")
    _scan_task = asyncio.create_task(scanner.run_scan(kind=kind, force=force))
    return {"status": "started", "kind": kind}


@app.post("/api/scan/stop")
async def stop_scan() -> dict[str, str]:
    if db.get_scan_state().get("running"):
        db.request_stop()
        return {"status": "stopping"}
    return {"status": "idle"}


@app.get("/api/scan/status")
async def scan_status() -> dict[str, Any]:
    return db.get_scan_state()


@app.get("/api/passes")
async def get_passes(view: Literal["peaks", "all"] = Query(default="peaks")) -> list[dict[str, Any]]:
    threshold = float(db.get_settings(include_secret=False)["min_star_rating"])
    return db.all_passes(threshold, view=view)


@app.post("/api/scores/import")
async def import_score(payload: ScoreImportRequest) -> dict[str, Any]:
    if db.get_scan_state().get("running"):
        raise HTTPException(status_code=409, detail="Finish or stop the current scan before importing a score.")
    try:
        return await scanner.import_score_reference(payload.value, payload.ruleset)
    except OsuApiError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/export.csv")
async def export_csv(view: Literal["peaks", "all"] = Query(default="peaks")) -> Response:
    content, _ = portability.build_csv(view)
    filename = f"peak-finder-{view}.csv"
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/export/csv")
async def save_csv_export(payload: CsvExportRequest) -> dict[str, Any]:
    try:
        return portability.save_csv(payload.view)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/export/html")
async def save_html_export(payload: HtmlExportRequest) -> dict[str, Any]:
    try:
        return portability.save_html_report(payload.content, payload.rows)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/data/reset")
async def reset_data(payload: ResetRequest) -> dict[str, bool]:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Confirmation is required.")
    if db.get_scan_state().get("running"):
        raise HTTPException(status_code=409, detail="Stop the current scan before resetting data.")
    db.reset_library(keep_difficulty_cache=not payload.clear_difficulty_cache)
    db.set_state("needs_full_refresh", False)
    return {"ok": True}


@app.post("/api/data/backup")
async def export_data_backup() -> dict[str, Any]:
    if db.get_scan_state().get("running"):
        raise HTTPException(status_code=409, detail="Stop the current scan before creating a portable backup.")
    try:
        return portability.create_backup(app.version)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/data/restore")
async def restore_data_backup(request: Request) -> dict[str, Any]:
    if db.get_scan_state().get("running"):
        raise HTTPException(status_code=409, detail="Stop the current scan before restoring data.")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > portability.MAX_BACKUP_BYTES:
                raise HTTPException(status_code=413, detail="The selected backup is larger than 512 MB.")
        except ValueError:
            pass
    filename = unquote(request.headers.get("x-peak-finder-filename", "backup.pfbackup"))
    payload = await request.body()
    try:
        return portability.restore_backup(payload, filename=filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/data/info")
async def data_info() -> dict[str, Any]:
    return portability.data_info()


@app.post("/api/data/open-exports")
async def open_exports() -> dict[str, Any]:
    try:
        return portability.open_exports_folder()
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# The production build is served by the same process, so the app has one port,
# one launcher, and no Node.js dependency for normal use.
STATIC_DIR = frontend_dist()
if STATIC_DIR.exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa_fallback(path: str):
        candidate = STATIC_DIR / path
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(STATIC_DIR / "index.html")
else:
    @app.get("/", include_in_schema=False)
    async def no_frontend() -> JSONResponse:
        return JSONResponse(
            {
                "message": "Peak Finder backend is running. Build the frontend with `npm run build`.",
                "docs": "/docs",
            }
        )
