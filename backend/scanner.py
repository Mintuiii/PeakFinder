"""Full-history import, fast recent sync, and manual score backfill."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db
from .stable_rank import normalized_statistics, stable_grade
from .osu_client import (
    REQUEST_INTERVAL_S,
    RULESETS,
    OsuApiError,
    OsuClient,
    canonical_mods_key,
    comparable_score_value,
    is_passed,
    is_stable_score,
    mod_acronyms,
    normalize_mods,
    parse_score_reference,
    ruleset_of,
    score_timestamp_value,
    stable_score_mods,
)

log = logging.getLogger("peak-finder.scanner")
PAGE_SIZE = 100
RECENT_PAGE_SIZE = 100
RECENT_MAX_PAGES = 10
RECENT_OVERLAP_MINUTES = 10
PASSED_INDEX_BATCH_SIZE = 100
# A 9-star threshold skips native/cached no-mod ratings below 3.5 stars.
# This practical floor removes obviously distant maps while retaining generous
# headroom for extreme stable mod stacks. Users can disable it for an exhaustive scan.
PREFILTER_ADDITIVE_HEADROOM = 5.5
PREFILTER_MULTIPLIER_HEADROOM = 2.5
CL_ONLY_MODS_KEY = canonical_mods_key([{"acronym": "CL"}])
DIFFICULTY_NEUTRAL_MODS = frozenset({"CL", "HD", "NF", "SD", "PF", "SO"})
INITIAL_SCORE_REQUEST_FACTOR = 1.15


def _scan_worker_count() -> int:
    try:
        configured = int(os.environ.get("PEAK_FINDER_SCAN_WORKERS", "3"))
    except ValueError:
        configured = 3
    return max(1, min(6, configured))


def _batch_size() -> int:
    try:
        configured = int(
            os.environ.get("PEAK_FINDER_PASSED_INDEX_BATCH_SIZE", str(PASSED_INDEX_BATCH_SIZE))
        )
    except ValueError:
        configured = PASSED_INDEX_BATCH_SIZE
    return max(10, min(100, configured))


def _batches(values: list[int], size: int) -> list[list[int]]:
    return [values[index:index + size] for index in range(0, len(values), size)]


def _phase_eta_seconds(
    total_units: int,
    completed_units: int,
    *,
    phase_started: float,
    request_count: int,
    request_count_start: int,
    initial_request_factor: float = 1.0,
) -> int:
    """Estimate remaining phase time from the paced API work, not the fast setup work.

    Full-history scans have a cheap batch/planning stage followed by expensive
    one-map score requests. Using the whole-scan average makes the estimate look
    minutes long when the API-paced work can take hours. This estimator resets
    at each phase and treats the known request count as the minimum workload.
    """
    remaining = max(0, int(total_units) - int(completed_units))
    if remaining <= 0:
        return 0

    if completed_units > 0:
        observed_requests = max(0, int(request_count) - int(request_count_start))
        requests_per_unit = max(1.0, observed_requests / completed_units)
        observed_seconds_per_unit = max(0.0, time.monotonic() - phase_started) / completed_units
        seconds_per_unit = max(
            REQUEST_INTERVAL_S * requests_per_unit,
            observed_seconds_per_unit,
        )
    else:
        seconds_per_unit = REQUEST_INTERVAL_S * max(1.0, initial_request_factor)

    return max(1, int(math.ceil(remaining * seconds_per_unit)))


def _pass_index_error_can_split(exc: OsuApiError) -> bool:
    match = re.search(r"HTTP\s+(\d+)", str(exc), re.IGNORECASE)
    return bool(match and int(match.group(1)) in {400, 413, 414, 422})


async def _query_passed_batch(
    client: OsuClient,
    user_id: str,
    batch: list[int],
    ruleset: str,
) -> tuple[set[int], set[int], list[str]]:
    """Query one pass-index batch, splitting only request-size failures.

    A single oversized or malformed batch used to disable batch filtering for
    every remaining map in a mode. That could turn a short index stage into
    thousands of one-by-one calls. Successful sub-batches are now retained and
    only the unresolved set IDs fall back to exhaustive checks.
    """
    try:
        passed = await client.passed_beatmaps(user_id, batch, ruleset)
        return passed, set(batch), []
    except OsuApiError as exc:
        if len(batch) > 1 and _pass_index_error_can_split(exc):
            midpoint = len(batch) // 2
            left = await _query_passed_batch(client, user_id, batch[:midpoint], ruleset)
            right = await _query_passed_batch(client, user_id, batch[midpoint:], ruleset)
            return (
                left[0] | right[0],
                left[1] | right[1],
                [*left[2], *right[2]],
            )
        return set(), set(), [str(exc)]


def _mods_keep_base_difficulty(mods: list[dict[str, Any]]) -> bool:
    return set(mod_acronyms(mods)).issubset(DIFFICULTY_NEUTRAL_MODS)


def _client_request_count(client: Any) -> int:
    try:
        return int(getattr(client, "request_count", 0) or 0)
    except (TypeError, ValueError):
        return 0


def prefilter_floor(threshold: float) -> float:
    """Return the practical no-mod floor used to avoid obviously distant score calls."""
    threshold = max(0.0, float(threshold))
    additive_floor = max(0.0, threshold - PREFILTER_ADDITIVE_HEADROOM)
    multiplier_floor = threshold / PREFILTER_MULTIPLIER_HEADROOM
    return max(0.0, min(additive_floor, multiplier_floor))


def _known_nomod_rating(
    meta: dict[str, Any],
    ruleset: str,
    cached_nomod: dict[tuple[int, str], float],
) -> float | None:
    beatmap_id = int(meta["beatmap_id"])
    native_ruleset = str(meta.get("ruleset") or "osu")
    if ruleset == native_ruleset and meta.get("nomod_star_rating") is not None:
        return float(meta["nomod_star_rating"])
    return cached_nomod.get((beatmap_id, ruleset))


def _apply_star_prefilter(
    meta: dict[str, Any],
    score_rulesets: list[str],
    threshold: float,
    enabled: bool,
    cached_nomod: dict[tuple[int, str], float],
) -> tuple[list[str], list[str]]:
    if not enabled:
        return list(score_rulesets), []
    floor = prefilter_floor(threshold)
    if floor <= 0:
        return list(score_rulesets), []

    candidates: list[str] = []
    skipped: list[str] = []
    for ruleset in score_rulesets:
        rating = _known_nomod_rating(meta, ruleset, cached_nomod)
        if rating is not None and rating < floor:
            skipped.append(ruleset)
        else:
            candidates.append(ruleset)
    return candidates, skipped


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _scan_config() -> dict[str, Any]:
    config = db.get_settings(include_secret=True)
    if not config.get("configured"):
        raise OsuApiError("Finish the one-time setup in Settings before scanning.")
    try:
        raw_threshold = config.get("min_star_rating")
        threshold = float(9.0 if raw_threshold in (None, "") else raw_threshold)
    except (TypeError, ValueError) as exc:
        raise OsuApiError("The star-rating threshold in Settings is invalid.") from exc
    if not 0.0 <= threshold <= 20.0:
        raise OsuApiError("The star-rating threshold must be between 0 and 20.")
    config["min_star_rating"] = threshold
    config["rulesets"] = [m for m in (config.get("rulesets") or ["osu"]) if m in RULESETS]
    if not config["rulesets"]:
        config["rulesets"] = ["osu"]
    config["fast_prefilter"] = bool(config.get("fast_prefilter", True))
    config["exclude_no_fail"] = bool(config.get("exclude_no_fail", True))
    config["exclude_easy"] = bool(config.get("exclude_easy", False))
    config["exclude_half_time"] = bool(config.get("exclude_half_time", False))
    return config


def _client(config: dict[str, Any]) -> OsuClient:
    return OsuClient(
        str(config.get("osu_client_id") or ""),
        str(config.get("osu_client_secret") or ""),
        on_request=db.bump_api_requests,
    )


def _ranked_status(beatmap: dict[str, Any]) -> str | None:
    status = beatmap.get("status")
    if status is not None:
        return str(status)
    ranked = beatmap.get("ranked")
    mapping = {-2: "graveyard", -1: "wip", 0: "pending", 1: "ranked", 2: "approved", 3: "qualified", 4: "loved"}
    try:
        return mapping.get(int(ranked))
    except (TypeError, ValueError):
        return None


def _is_ranked(beatmap: dict[str, Any]) -> bool:
    return _ranked_status(beatmap) == "ranked"


def _rulesets_for_beatmap(native_ruleset: str, enabled: set[str]) -> list[str]:
    """Return score rulesets that can exist for a played beatmap.

    Native osu!standard maps can be converted to the other stable rulesets.
    Beatmaps authored for taiko, catch, or mania only use their native mode.
    """
    native = native_ruleset if native_ruleset in RULESETS else "osu"
    if native == "osu":
        return [ruleset for ruleset in RULESETS if ruleset in enabled]
    return [native] if native in enabled else []


def _beatmap_meta(payload: dict[str, Any], playcount: int | None = None) -> dict[str, Any]:
    beatmap = dict(payload.get("beatmap") or payload)
    beatmapset = payload.get("beatmapset") or beatmap.get("beatmapset") or {}
    # Some score endpoints put ranked status only on the beatmapset object.
    if _ranked_status(beatmap) is None and _ranked_status(beatmapset) is not None:
        beatmap["status"] = _ranked_status(beatmapset)
    beatmap_id = payload.get("beatmap_id") or beatmap.get("id")
    beatmapset_id = payload.get("beatmapset_id") or beatmap.get("beatmapset_id") or beatmapset.get("id")
    covers = beatmapset.get("covers") or {}
    return {
        "beatmap_id": int(beatmap_id) if beatmap_id is not None else None,
        "beatmapset_id": int(beatmapset_id) if beatmapset_id is not None else None,
        "title": beatmapset.get("title") or "Unknown title",
        "artist": beatmapset.get("artist") or "Unknown artist",
        "difficulty_name": beatmap.get("version") or "Unknown difficulty",
        "ruleset": beatmap.get("mode") or beatmap.get("ruleset") or payload.get("ruleset") or payload.get("mode"),
        "playcount": playcount,
        "ranked_status": _ranked_status(beatmap),
        "nomod_star_rating": beatmap.get("difficulty_rating"),
        "cover_url": covers.get("cover@2x") or covers.get("cover") or covers.get("card@2x") or covers.get("card") or covers.get("list"),
        "beatmap": beatmap,
        "beatmapset": beatmapset,
    }


def _map_label(meta: dict[str, Any]) -> str:
    return f"{meta.get('artist')} - {meta.get('title')} [{meta.get('difficulty_name')}]"


def _score_user_id(score: dict[str, Any]) -> str | None:
    value = score.get("user_id") or (score.get("user") or {}).get("id")
    return str(value) if value is not None else None


def _stable_score_id(score: dict[str, Any]) -> Any:
    """Prefer the public legacy ID used by stable score URLs and API routes."""
    for key in ("legacy_score_id", "best_id", "id"):
        value = score.get(key)
        if value not in (None, ""):
            return value
    return None


def _score_key(score: dict[str, Any], ruleset: str, beatmap_id: int) -> str:
    # legacy_score_id is consistent across stable score endpoints and links.
    score_id = _stable_score_id(score)
    if score_id is not None:
        return f"{ruleset}:{score_id}"
    raw = json.dumps(
        {
            "beatmap_id": beatmap_id,
            "ruleset": ruleset,
            "ended_at": score_timestamp_value(score),
            "score": comparable_score_value(score),
            "mods": stable_score_mods(score),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return "derived:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _is_no_fail(score: dict[str, Any]) -> bool:
    return "NF" in mod_acronyms(score.get("mods") or [])


def _excluded_mod_reason(score: dict[str, Any], config: dict[str, Any]) -> str | None:
    mods = set(mod_acronyms(score.get("mods") or []))
    if config.get("exclude_no_fail", True) and "NF" in mods:
        return "No Fail play"
    if config.get("exclude_easy", False) and "EZ" in mods:
        return "Easy play"
    if config.get("exclude_half_time", False) and "HT" in mods:
        return "Half Time play"
    return None


async def test_connection(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    config = db.get_settings(include_secret=True)
    for key, value in (overrides or {}).items():
        if value not in (None, ""):
            config[key] = value
    client = _client(config)
    try:
        profile = await client.user(str(config.get("osu_user_id") or ""))
        compact = {
            "id": profile.get("id"),
            "username": profile.get("username"),
            "avatar_url": profile.get("avatar_url"),
            "country_code": profile.get("country_code"),
            "default_group": profile.get("default_group"),
            "is_active": profile.get("is_active"),
        }
        return compact
    finally:
        await client.aclose()


async def run_scan(kind: str = "recent", force: bool = False) -> None:
    config: dict[str, Any] | None = None
    client: OsuClient | None = None
    try:
        config = _scan_config()
        client = _client(config)
        if kind in {"full", "rebuild"}:
            await _run_full_scan(client, config, force=force or kind == "rebuild", rebuild=kind == "rebuild")
        else:
            await _run_recent_sync(client, config)
    except OsuApiError as exc:
        db.finish_scan(error=str(exc))
    except Exception as exc:  # noqa: BLE001
        log.exception("Scan crashed")
        db.finish_scan(error=f"Unexpected error: {exc}")
    finally:
        if client is not None:
            await client.aclose()


async def _collect_most_played(client: OsuClient, user_id: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    offset = 0
    while True:
        if db.should_stop():
            break
        db.update_scan_progress(
            phase="Loading play history",
            message=f"Loaded {len(entries):,} played difficulties...",
        )
        page = await client.most_played(user_id, offset=offset, limit=PAGE_SIZE)
        if not page:
            break
        entries.extend(page)
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
    return entries


async def _collect_stable_pass_index(
    client: OsuClient,
    user_id: str,
    candidates: list[tuple[dict[str, Any], int, list[str]]],
) -> tuple[dict[str, set[int]], dict[str, set[int]], list[str]]:
    """Batch-check which candidate difficulties have any stable pass.

    ``covered`` records the beatmapsets whose response completed successfully.
    A missing beatmap ID is only treated as an exact no-pass result when its set
    is covered. Failed request-size batches are split; unrelated batches still
    keep their exact coverage instead of forcing a whole-mode fallback.
    """
    passed = {ruleset: set() for ruleset in RULESETS}
    covered = {ruleset: set() for ruleset in RULESETS}
    fallback_modes: list[str] = []
    size = _batch_size()

    batches_by_ruleset: dict[str, list[list[int]]] = {}
    for ruleset in RULESETS:
        set_ids = sorted(
            {
                int(meta["beatmapset_id"])
                for meta, _playcount, score_rulesets in candidates
                if ruleset in score_rulesets and meta.get("beatmapset_id") is not None
            }
        )
        batches_by_ruleset[ruleset] = _batches(set_ids, size)

    total_batches = sum(len(items) for items in batches_by_ruleset.values())
    if not total_batches:
        return passed, covered, fallback_modes

    completed = 0
    phase_started = time.monotonic()
    phase_request_start = _client_request_count(client)
    phase_started_at = int(time.time())
    db.update_scan_progress(
        phase="Checking stable-pass index",
        message="Batch-checking which played difficulties have any verified stable pass...",
        total=total_batches,
        processed=0,
        phase_started_at=phase_started_at,
        phase_total=total_batches,
        phase_processed=0,
        eta_seconds=_phase_eta_seconds(
            total_batches,
            0,
            phase_started=phase_started,
            request_count=_client_request_count(client),
            request_count_start=phase_request_start,
        ),
        work_unit="batches",
    )

    for ruleset in RULESETS:
        for batch in batches_by_ruleset[ruleset]:
            if db.should_stop():
                return passed, covered, fallback_modes

            batch_passed, batch_covered, errors = await _query_passed_batch(
                client, user_id, batch, ruleset
            )
            passed[ruleset].update(batch_passed)
            covered[ruleset].update(batch_covered)
            if errors:
                if ruleset not in fallback_modes:
                    fallback_modes.append(ruleset)
                log.warning(
                    "Stable-pass index partially unavailable for %s; %s set(s) will use exhaustive fallback: %s",
                    ruleset,
                    len(batch) - len(batch_covered),
                    errors[0],
                )

            completed += 1
            eta_seconds = _phase_eta_seconds(
                total_batches,
                completed,
                phase_started=phase_started,
                request_count=_client_request_count(client),
                request_count_start=phase_request_start,
            )
            db.update_scan_progress(
                processed=completed,
                phase_processed=completed,
                eta_seconds=eta_seconds,
                message=(
                    f"Stable-pass index: {completed:,}/{total_batches:,} batches checked "
                    f"({sum(len(values) for values in passed.values()):,} passed difficulties found)"
                    + (" · partial fallback active" if fallback_modes else "")
                ),
            )

    return passed, covered, fallback_modes


async def _run_full_scan(client: OsuClient, config: dict[str, Any], *, force: bool,
                         rebuild: bool) -> None:
    scan_anchor = _now_iso()
    user_id = str(config["osu_user_id"])
    threshold = float(config["min_star_rating"])
    rulesets = set(config["rulesets"])
    fast_prefilter = bool(config.get("fast_prefilter", True))
    floor = prefilter_floor(threshold) if fast_prefilter else 0.0

    if rebuild:
        db.update_scan_progress(
            phase="Resetting library",
            message="Keeping cached star calculations...",
            phase_started_at=int(time.time()),
            phase_processed=0,
            phase_total=0,
            eta_seconds=None,
            work_unit=None,
        )
        db.reset_library(keep_difficulty_cache=True)

    db.update_scan_progress(
        phase="Loading play history",
        message="Loading your played difficulties in API pages...",
        phase_started_at=int(time.time()),
        phase_processed=0,
        phase_total=0,
        eta_seconds=None,
        work_unit="pages",
    )
    entries = await _collect_most_played(client, user_id)
    if db.should_stop():
        db.finish_scan(result={"kind": "full", "stopped": True})
        return

    db.update_scan_progress(
        phase="Planning full history",
        message="Indexing maps and removing checks that can be answered locally...",
        total=len(entries),
        processed=0,
        skipped=0,
        prefiltered=0,
        found=0,
        updated=0,
        phase_started_at=int(time.time()),
        phase_processed=0,
        phase_total=len(entries),
        eta_seconds=None,
        work_unit="maps",
    )

    cached_playcounts = db.get_cached_playcounts()
    cached_nomod = db.get_difficulties_for_mods_key(CL_ONLY_MODS_KEY)
    metas: list[dict[str, Any]] = []
    missing_entries = 0
    for entry in entries:
        meta = _beatmap_meta(entry, playcount=int(entry.get("count") or 0))
        if meta.get("beatmap_id") is None:
            missing_entries += 1
            continue
        metas.append(meta)
    db.upsert_beatmaps(metas)

    # First remove maps answered entirely from local metadata. The remaining
    # candidates are then checked against osu!'s batched stable-pass index.
    preindex_candidates: list[tuple[dict[str, Any], int, list[str], list[str]]] = []
    clear_ids: list[int] = []
    local_checkpoints: list[tuple[int, int]] = []
    unchanged = 0
    excluded = missing_entries
    star_prefiltered_maps = 0
    star_prefiltered_checks = 0

    for index, meta in enumerate(metas):
        if index % 250 == 0 and db.should_stop():
            db.finish_scan(
                result={"kind": "full", "stopped": True},
                warning="The import was stopped safely during scan planning.",
            )
            return

        beatmap_id = int(meta["beatmap_id"])
        playcount = int(meta.get("playcount") or 0)
        native_ruleset = str(meta.get("ruleset") or "osu")
        score_rulesets = _rulesets_for_beatmap(native_ruleset, rulesets)

        if not score_rulesets:
            clear_ids.append(beatmap_id)
            local_checkpoints.append((beatmap_id, playcount))
            excluded += 1
            continue
        if config.get("ranked_only", True) and not _is_ranked(meta["beatmap"]):
            clear_ids.append(beatmap_id)
            local_checkpoints.append((beatmap_id, playcount))
            excluded += 1
            continue
        if not force and cached_playcounts.get(beatmap_id) == playcount:
            unchanged += 1
            continue

        request_rulesets, skipped_rulesets = _apply_star_prefilter(
            meta,
            score_rulesets,
            threshold,
            fast_prefilter,
            cached_nomod,
        )
        star_prefiltered_checks += len(skipped_rulesets)
        if not request_rulesets:
            star_prefiltered_maps += 1
            # This is intentionally not checkpointed during an incomplete
            # first import. Re-planning it is cheap, and it means changing the
            # threshold or disabling the heuristic before resuming cannot make
            # a locally skipped map look fully scanned.
            continue
        preindex_candidates.append(
            (meta, playcount, score_rulesets, request_rulesets)
        )

    if clear_ids:
        db.clear_scores_for_beatmaps(clear_ids)
    if local_checkpoints:
        db.mark_beatmaps_scanned(local_checkpoints)

    passed_by_ruleset, covered_by_ruleset, pass_index_fallback_modes = (
        await _collect_stable_pass_index(
            client,
            user_id,
            [
                (meta, playcount, request_rulesets)
                for meta, playcount, _all_rulesets, request_rulesets
                in preindex_candidates
            ],
        )
    )
    if db.should_stop():
        db.finish_scan(
            result={"kind": "full", "stopped": True},
            warning="The import was stopped safely while checking the stable-pass index.",
        )
        return

    work_items: list[tuple[dict[str, Any], int, list[str], list[str]]] = []
    exact_clear_pairs: list[tuple[int, str]] = []
    exact_checkpoints: list[tuple[int, int]] = []
    exact_prefiltered_maps = 0
    exact_prefiltered_checks = 0
    for meta, playcount, all_rulesets, request_rulesets in preindex_candidates:
        beatmap_id = int(meta["beatmap_id"])
        beatmapset_id = meta.get("beatmapset_id")
        exact_candidates: list[str] = []
        for score_ruleset in request_rulesets:
            covered = (
                beatmapset_id is not None
                and int(beatmapset_id) in covered_by_ruleset[score_ruleset]
            )
            if covered and beatmap_id not in passed_by_ruleset[score_ruleset]:
                exact_prefiltered_checks += 1
                exact_clear_pairs.append((beatmap_id, score_ruleset))
            else:
                exact_candidates.append(score_ruleset)

        if not exact_candidates:
            exact_prefiltered_maps += 1
            exact_checkpoints.append((beatmap_id, playcount))
            continue
        work_items.append((meta, playcount, all_rulesets, exact_candidates))

    if exact_clear_pairs:
        db.clear_auto_scores_for_beatmap_rulesets(exact_clear_pairs)
    if exact_checkpoints:
        db.mark_beatmaps_scanned(exact_checkpoints)

    prefiltered_maps = star_prefiltered_maps + exact_prefiltered_maps
    prefiltered_checks = star_prefiltered_checks + exact_prefiltered_checks

    # Show likely peaks first and let a few workers overlap network latency.
    # OsuClient still enforces one global request-start interval, so this does
    # not turn the scan into an API burst.
    def work_priority(item: tuple[dict[str, Any], int, list[str], list[str]]) -> tuple[float, int]:
        meta, playcount, _all_rulesets, request_rulesets = item
        known = [
            value
            for ruleset in request_rulesets
            if (value := _known_nomod_rating(meta, ruleset, cached_nomod)) is not None
        ]
        return (max(known, default=-1.0), playcount)

    work_items.sort(key=work_priority, reverse=True)
    processed = excluded + unchanged + prefiltered_maps
    skipped = processed
    found = 0
    updated = 0
    warnings: list[str] = []
    worker_count = min(_scan_worker_count(), len(work_items)) if work_items else 0
    score_checks_total = sum(len(item[3]) for item in work_items)
    phase_completed = 0
    phase_started = time.monotonic()
    phase_request_start = _client_request_count(client)
    phase_started_at = int(time.time())
    floor_note = (
        f" A practical {floor:.2f}★ no-mod floor avoided "
        f"{star_prefiltered_checks:,} mode check{'s' if star_prefiltered_checks != 1 else ''}."
        if floor > 0 and star_prefiltered_checks
        else ""
    )
    index_note = (
        f" The stable-pass index avoided {exact_prefiltered_checks:,} exact no-pass "
        f"check{'s' if exact_prefiltered_checks != 1 else ''}."
        if exact_prefiltered_checks
        else ""
    )
    fallback_note = (
        f" Partial exhaustive fallback is active for {', '.join(pass_index_fallback_modes)}."
        if pass_index_fallback_modes
        else ""
    )
    db.update_scan_progress(
        phase="Scanning full history",
        message=(
            f"Checking {len(work_items):,} candidate maps across "
            f"{score_checks_total:,} API-paced score checks with "
            f"{worker_count} worker{'s' if worker_count != 1 else ''}."
            f"{index_note}{floor_note}{fallback_note}"
        ),
        total=len(entries),
        processed=processed,
        skipped=skipped,
        prefiltered=prefiltered_checks,
        found=0,
        updated=0,
        phase_started_at=phase_started_at,
        phase_total=score_checks_total,
        phase_processed=0,
        eta_seconds=_phase_eta_seconds(
            score_checks_total,
            0,
            phase_started=phase_started,
            request_count=_client_request_count(client),
            request_count_start=phase_request_start,
            initial_request_factor=INITIAL_SCORE_REQUEST_FACTOR,
        ) if score_checks_total else 0,
        work_unit="score checks",
    )

    queue: asyncio.Queue[tuple[dict[str, Any], int, list[str], list[str]]] = asyncio.Queue()
    for item in work_items:
        queue.put_nowait(item)
    counter_lock = asyncio.Lock()
    stopped = asyncio.Event()
    eta_done = asyncio.Event()

    def current_eta() -> int:
        return (
            _phase_eta_seconds(
                score_checks_total,
                phase_completed,
                phase_started=phase_started,
                request_count=_client_request_count(client),
                request_count_start=phase_request_start,
                initial_request_factor=INITIAL_SCORE_REQUEST_FACTOR,
            )
            if score_checks_total
            else 0
        )

    async def eta_heartbeat() -> None:
        """Keep the slow singles ETA alive even while a map is in flight."""
        while not eta_done.is_set():
            try:
                await asyncio.wait_for(eta_done.wait(), timeout=1.0)
                break
            except asyncio.TimeoutError:
                pass
            async with counter_lock:
                completed = phase_completed
                eta_seconds = current_eta()
            db.update_scan_progress(
                phase_processed=completed,
                eta_seconds=eta_seconds,
            )

    async def worker() -> None:
        nonlocal processed, skipped, found, updated, phase_completed
        while not stopped.is_set():
            if db.should_stop():
                stopped.set()
                return
            try:
                meta, playcount, all_rulesets, request_rulesets = queue.get_nowait()
            except asyncio.QueueEmpty:
                return

            beatmap_id = int(meta["beatmap_id"])
            map_label = _map_label(meta)
            map_updated = False
            map_had_error = False
            interrupted = False
            local_found = 0
            local_warnings: list[str] = []
            try:
                db.update_scan_progress(
                    current_map=map_label,
                    message=(
                        f"Checking API-verified osu!stable scores · "
                        f"{prefiltered_checks:,} unnecessary mode checks avoided"
                        if prefiltered_checks
                        else "Checking API-verified osu!stable scores..."
                    ),
                )
                # Remove modes that are no longer enabled, while retaining data
                # from a mode skipped only by the performance prefilter.
                db.clear_scores_outside_rulesets(beatmap_id, all_rulesets)
                for score_ruleset in request_rulesets:
                    if db.should_stop():
                        interrupted = True
                        stopped.set()
                        break
                    try:
                        scores = await client.scores_for_beatmap(
                            beatmap_id, user_id, score_ruleset
                        )
                        records = await _score_records(
                            client, scores, meta, config, source="full", manual=False
                        )
                        db.replace_auto_scores_for_beatmap_ruleset(
                            beatmap_id, score_ruleset, records
                        )
                        map_updated = True
                        local_found += sum(
                            1 for record in records
                            if record["star_rating"] >= threshold
                        )
                    except OsuApiError as exc:
                        map_had_error = True
                        log.warning(
                            "Could not refresh beatmap %s in %s: %s",
                            beatmap_id,
                            score_ruleset,
                            exc,
                        )
                        local_warnings.append(
                            f"{map_label} ({score_ruleset}): {exc}"
                        )
                    finally:
                        # Publish one completed score check immediately. Previously
                        # this waited for every mode on the current map, which made
                        # the singles ETA appear frozen or disappear for minutes.
                        async with counter_lock:
                            phase_completed += 1
                            completed = phase_completed
                            eta_seconds = current_eta()
                        db.update_scan_progress(
                            current_map=map_label,
                            phase_processed=completed,
                            eta_seconds=eta_seconds,
                        )

                if not interrupted and not map_had_error:
                    db.mark_beatmap_scanned(beatmap_id, playcount)
            finally:
                queue.task_done()

            async with counter_lock:
                processed += 1
                found += local_found
                if map_updated:
                    updated += 1
                if map_had_error or interrupted:
                    skipped += 1
                warnings.extend(local_warnings)
                progress = {
                    "processed": processed,
                    "skipped": skipped,
                    "prefiltered": prefiltered_checks,
                    "found": found,
                    "updated": updated,
                    "current_map": map_label,
                    "phase_processed": phase_completed,
                    "eta_seconds": current_eta(),
                }
            db.update_scan_progress(**progress)

    eta_task = asyncio.create_task(eta_heartbeat()) if score_checks_total else None
    workers = [asyncio.create_task(worker()) for _ in range(worker_count)] if work_items else []
    try:
        if workers:
            await asyncio.gather(*workers)
    finally:
        eta_done.set()
        if eta_task is not None:
            await eta_task

    if stopped.is_set() or db.should_stop():
        db.finish_scan(
            result={
                "kind": "full",
                "stopped": True,
                "processed": processed,
                "updated_maps": updated,
                "prefiltered_checks": prefiltered_checks,
                "stable_pass_index_checks_avoided": exact_prefiltered_checks,
                "low_star_checks_avoided": star_prefiltered_checks,
            },
            warning="The import was stopped safely. Run it again to resume from the cached maps.",
        )
        return

    db.set_state("first_scan_completed", True)
    db.set_state("last_full_scan_at", _now_iso())
    # Anchor at scan start so plays made during a long first import are caught next time.
    db.set_state("last_recent_sync_at", scan_anchor)
    db.set_state("needs_full_refresh", False)
    db.set_state("history_prefilter_floor", floor)
    db.set_state("history_prefilter_enabled", fast_prefilter)
    db.set_state("stable_pass_index_fallback_modes", pass_index_fallback_modes)
    warning = None
    if warnings:
        if rebuild:
            warning = f"{len(warnings)} map mode(s) could not be imported and may be missing from this rebuild."
        else:
            warning = f"{len(warnings)} map mode(s) could not be refreshed and kept their previous saved data."
    db.finish_scan(
        result={
            "kind": "full",
            "processed": processed,
            "updated_maps": updated,
            "qualifying_scores_seen": found,
            "skipped": skipped,
            "prefiltered_maps": prefiltered_maps,
            "prefiltered_checks": prefiltered_checks,
            "stable_pass_index_checks_avoided": exact_prefiltered_checks,
            "stable_pass_index_maps_skipped": exact_prefiltered_maps,
            "low_star_checks_avoided": star_prefiltered_checks,
            "low_star_maps_skipped": star_prefiltered_maps,
            "stable_pass_index_fallback_modes": pass_index_fallback_modes,
            "prefilter_floor": floor,
            "workers": worker_count,
        },
        warning=warning,
    )


async def _recent_pages(client: OsuClient, user_id: str, ruleset: str,
                        cutoff: datetime) -> tuple[list[dict[str, Any]], bool]:
    scores: list[dict[str, Any]] = []
    offset = 0
    truncated = False
    for _ in range(RECENT_MAX_PAGES):
        if db.should_stop():
            break
        page = await client.recent_scores(
            user_id, ruleset, offset=offset, limit=RECENT_PAGE_SIZE
        )
        if not page:
            break
        scores.extend(page)
        parsed_times = [
            value for value in
            (_parse_datetime(score_timestamp_value(score)) for score in page)
            if value is not None
        ]
        oldest = min(parsed_times) if parsed_times else None
        if len(page) < RECENT_PAGE_SIZE or (oldest is not None and oldest <= cutoff):
            break
        offset += RECENT_PAGE_SIZE
    else:
        # We consumed the safety cap without reaching the previous sync time.
        truncated = True
    return scores, truncated


async def _run_recent_sync(client: OsuClient, config: dict[str, Any]) -> None:
    scan_anchor = _now_iso()
    anchor_dt = _parse_datetime(scan_anchor) or datetime.now(timezone.utc)
    user_id = str(config["osu_user_id"])
    threshold = float(config["min_star_rating"])
    last_sync = _parse_datetime(db.get_state("last_recent_sync_at"))
    if last_sync is None:
        last_sync = anchor_dt - timedelta(days=1)
    cutoff = last_sync - timedelta(minutes=RECENT_OVERLAP_MINUTES)

    gap_warning = None
    if anchor_dt - last_sync > timedelta(hours=30):
        gap_warning = (
            "There has been a long gap since the last sync. osu!'s recent-score feed may not "
            "contain every missed play; paste any missing score link with Add missed score."
        )

    db.update_scan_progress(
        phase="Checking recent stable plays",
        message="Fetching verified osu!stable plays newer than your last sync...",
        total=0,
        phase_started_at=int(time.time()),
        phase_processed=0,
        phase_total=0,
        eta_seconds=None,
        work_unit="scores",
    )

    candidates: dict[str, dict[str, Any]] = {}
    truncated_modes: list[str] = []
    for ruleset in config["rulesets"]:
        page_scores, truncated = await _recent_pages(client, user_id, ruleset, cutoff)
        if truncated:
            truncated_modes.append(ruleset)
        for score in page_scores:
            ended = _parse_datetime(score_timestamp_value(score))
            if ended is not None and ended < cutoff:
                continue
            beatmap_id = score.get("beatmap_id") or (score.get("beatmap") or {}).get("id")
            if beatmap_id is None:
                continue
            mode = ruleset_of(score, ruleset)
            candidates[_score_key(score, mode, int(beatmap_id))] = score

    ordered = sorted(
        candidates.values(),
        key=lambda score: _parse_datetime(score_timestamp_value(score)) or datetime.min.replace(tzinfo=timezone.utc),
    )
    recent_phase_started = time.monotonic()
    recent_request_start = _client_request_count(client)
    db.update_scan_progress(
        total=len(ordered),
        processed=0,
        skipped=0,
        found=0,
        updated=0,
        phase_started_at=int(time.time()),
        phase_processed=0,
        phase_total=len(ordered),
        eta_seconds=_phase_eta_seconds(
            len(ordered),
            0,
            phase_started=recent_phase_started,
            request_count=_client_request_count(client),
            request_count_start=recent_request_start,
            initial_request_factor=INITIAL_SCORE_REQUEST_FACTOR,
        ) if ordered else 0,
        work_unit="scores",
    )

    processed = skipped = found = updated = 0
    ignored_reasons: dict[str, int] = {}
    for score in ordered:
        if db.should_stop():
            break
        try:
            result = await _import_score_object(
                client,
                score,
                config,
                source="recent",
                manual=False,
                expected_user_id=user_id,
            )
        except OsuApiError as exc:
            log.warning("Could not import a recent score: %s", exc)
            result = {
                "status": "ignored",
                "reason": "API error",
                "map_label": "Recent score",
            }
        processed += 1
        if result["status"] == "imported":
            updated += 1
            if result.get("qualifies"):
                found += 1
        else:
            skipped += 1
            reason = str(result.get("reason") or "unchanged")
            ignored_reasons[reason] = ignored_reasons.get(reason, 0) + 1
        db.update_scan_progress(
            processed=processed,
            skipped=skipped,
            found=found,
            updated=updated,
            current_map=result.get("map_label"),
            phase_processed=processed,
            eta_seconds=_phase_eta_seconds(
                len(ordered),
                processed,
                phase_started=recent_phase_started,
                request_count=_client_request_count(client),
                request_count_start=recent_request_start,
                initial_request_factor=INITIAL_SCORE_REQUEST_FACTOR,
            ) if ordered else 0,
        )

    if db.should_stop():
        db.finish_scan(
            result={"kind": "recent", "stopped": True, "processed": processed},
            warning="The sync was stopped safely. Run it again to finish checking recent plays.",
        )
        return

    warnings = [gap_warning] if gap_warning else []
    if truncated_modes:
        mode_list = ", ".join(truncated_modes)
        warnings.append(
            f"The recent-score feed hit its safety limit for {mode_list}. "
            "Use Add missed score for any play that is not shown."
        )
    db.set_state("last_recent_sync_at", scan_anchor)
    db.finish_scan(
        result={
            "kind": "recent",
            "scores_checked": processed,
            "scores_imported": updated,
            "qualifying_scores": found,
            "ignored": ignored_reasons,
        },
        warning=" ".join(warnings) or None,
    )


async def import_score_reference(value: str, ruleset: str | None = None) -> dict[str, Any]:
    config = _scan_config()
    score_id, parsed_ruleset = parse_score_reference(value, ruleset)
    client = _client(config)
    try:
        score = await client.score(score_id, parsed_ruleset)
        result = await _import_score_object(
            client,
            score,
            config,
            source="manual",
            manual=True,
            expected_user_id=str(config["osu_user_id"]),
        )
        result["score_id"] = score_id
        return result
    finally:
        await client.aclose()


async def _ensure_score_metadata(client: OsuClient, score: dict[str, Any]) -> dict[str, Any]:
    if score.get("beatmap"):
        return score
    beatmap_id = score.get("beatmap_id")
    if beatmap_id is None:
        raise OsuApiError("The score response did not include a beatmap ID.")
    beatmap = await client.beatmap(int(beatmap_id))
    copy = dict(score)
    copy["beatmap"] = beatmap
    if beatmap.get("beatmapset"):
        copy["beatmapset"] = beatmap["beatmapset"]
    return copy


async def _import_score_object(client: OsuClient, score: dict[str, Any],
                               config: dict[str, Any], *, source: str, manual: bool,
                               expected_user_id: str) -> dict[str, Any]:
    actual_user = _score_user_id(score)
    if actual_user is not None and str(actual_user) != str(expected_user_id):
        raise OsuApiError("That score belongs to a different osu! user than the one in Settings.")

    # CL is selectable in lazer, so the legacy score marker is the actual
    # stable-client proof. Verified stable rows receive a normalized CL marker.
    if not is_stable_score(score):
        map_label = "Score not added"
        if score.get("beatmap"):
            map_label = _map_label(_beatmap_meta(score))
        return {
            "status": "ignored",
            "reason": "not an osu!stable play (the score has no legacy score ID)",
            "map_label": map_label,
        }

    score = await _ensure_score_metadata(client, score)
    meta = _beatmap_meta(score)
    beatmap_id = meta.get("beatmap_id")
    if beatmap_id is None:
        return {"status": "ignored", "reason": "missing beatmap", "map_label": "Unknown map"}

    map_label = _map_label(meta)
    db.upsert_beatmap(meta)
    ruleset = ruleset_of(score, meta.get("ruleset"))
    key = _score_key(score, ruleset, beatmap_id)
    if db.score_exists(key):
        return {"status": "ignored", "reason": "already saved", "map_label": map_label}
    if ruleset not in set(config["rulesets"]):
        return {"status": "ignored", "reason": "mode disabled", "map_label": map_label}
    if not is_passed(score):
        return {"status": "ignored", "reason": "failed play", "map_label": map_label}
    excluded_reason = _excluded_mod_reason(score, config)
    if excluded_reason:
        return {"status": "ignored", "reason": excluded_reason, "map_label": map_label}
    if config.get("ranked_only", True) and not _is_ranked(meta["beatmap"]):
        return {"status": "ignored", "reason": "map is not ranked", "map_label": map_label}

    records = await _score_records(
        client, [score], meta, config, source=source, manual=manual
    )
    if not records:
        return {"status": "ignored", "reason": "difficulty unavailable", "map_label": map_label}
    record = records[0]
    db.upsert_score(record)
    return {
        "status": "imported",
        "map_label": map_label,
        "star_rating": record["star_rating"],
        "qualifies": record["star_rating"] >= float(config["min_star_rating"]),
        "manual": manual,
    }


async def _score_records(client: OsuClient, scores: list[dict[str, Any]],
                         meta: dict[str, Any], config: dict[str, Any], *,
                         source: str, manual: bool) -> list[dict[str, Any]]:
    beatmap_id = int(meta["beatmap_id"])
    native_ruleset = meta.get("ruleset") or "osu"
    usable: list[tuple[dict[str, Any], str, list[dict[str, Any]], str]] = []

    for score in scores:
        if not is_stable_score(score):
            continue
        if not is_passed(score):
            continue
        if _excluded_mod_reason(score, config):
            continue
        ruleset = ruleset_of(score, native_ruleset)
        if ruleset not in set(config["rulesets"]):
            continue
        mods = stable_score_mods(score)
        mods_key = canonical_mods_key(mods)
        usable.append((score, ruleset, mods, mods_key))

    if not usable:
        return []

    ratings: dict[tuple[str, str], float] = {}
    pending: dict[tuple[str, str], tuple[list[dict[str, Any]], asyncio.Task[float]]] = {}
    for _, ruleset, mods, mods_key in usable:
        group_key = (ruleset, mods_key)
        if group_key in ratings or group_key in pending:
            continue
        cached = db.get_difficulty(beatmap_id, ruleset, mods_key)
        if cached is not None:
            ratings[group_key] = cached
            continue

        base_sr = (
            meta.get("nomod_star_rating")
            if ruleset == native_ruleset
            else db.get_difficulty(beatmap_id, ruleset, CL_ONLY_MODS_KEY)
        )
        if base_sr is not None and _mods_keep_base_difficulty(mods):
            # CL, HD, SD, PF, SO, and NF do not alter star difficulty. Reuse the
            # native or cached converted no-mod value instead of spending an
            # additional attributes request for each cosmetic-only mod set.
            ratings[group_key] = float(base_sr)
            db.set_difficulty(beatmap_id, ruleset, mods_key, float(base_sr))
        else:
            pending[group_key] = (
                mods,
                asyncio.create_task(client.star_rating(beatmap_id, mods, ruleset)),
            )

    # Unique mod combinations are independent. Running them together overlaps
    # network latency, while OsuClient's shared pacer still spaces request starts.
    pending_items = list(pending.items())
    if pending_items:
        values = await asyncio.gather(*(item[1][1] for item in pending_items))
        for (group_key, (_mods, _task)), star_rating in zip(pending_items, values):
            ruleset, mods_key = group_key
            db.set_difficulty(beatmap_id, ruleset, mods_key, star_rating)
            ratings[group_key] = star_rating

    records: list[dict[str, Any]] = []
    for score, ruleset, mods, mods_key in usable:
        star_rating = ratings[(ruleset, mods_key)]
        statistics = normalized_statistics(score.get("statistics") or {})
        rank_grade, rank_source = stable_grade(
            ruleset, score.get("accuracy"), statistics, mods
        )
        records.append(
            {
                "score_key": _score_key(score, ruleset, beatmap_id),
                "score_id": str(_stable_score_id(score) or "") or None,
                "beatmap_id": beatmap_id,
                "user_id": _score_user_id(score),
                "ruleset": ruleset,
                "mods": mods,
                "mods_key": mods_key,
                "star_rating": star_rating,
                "pp": score.get("pp"),
                "accuracy": score.get("accuracy"),
                "max_combo": score.get("max_combo"),
                "rank_grade": rank_grade,
                "rank_source": rank_source or "pending-refresh",
                "statistics": statistics,
                "score_value": comparable_score_value(score),
                "ended_at": score_timestamp_value(score),
                "source": source,
                "manual": manual,
                "is_stable": True,
            }
        )
    return records
