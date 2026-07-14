"""Small, rate-limited osu! API v2 client used by Peak Finder."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections.abc import Callable
from typing import Any

import httpx

API_BASE = "https://osu.ppy.sh/api/v2"
API_VERSION = "20220705"
REQUEST_INTERVAL_S = 1.01
RATE_LIMIT_RETRIES = 5
RULESETS = ["osu", "taiko", "fruits", "mania"]
RULESET_IDS = {ruleset: index for index, ruleset in enumerate(RULESETS)}
CLASSIC_MOD_ACRONYM = "CL"


class OsuApiError(Exception):
    """Raised with a message that is safe to display in the app."""


class OsuClient:
    def __init__(self, client_id: str, client_secret: str,
                 on_request: Callable[[], None] | None = None):
        self.client_id = str(client_id or "").strip()
        self.client_secret = str(client_secret or "").strip()
        if not self.client_id or not self.client_secret:
            raise OsuApiError("Add your osu! API client ID and secret in Settings first.")
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._last_request_at = 0.0
        self._token_lock = asyncio.Lock()
        self._pace_lock = asyncio.Lock()
        self._sr_cache: dict[tuple[int, str, str], float] = {}
        self.request_count = 0
        try:
            max_connections = max(
                2,
                min(12, int(os.environ.get("PEAK_FINDER_MAX_CONCURRENCY", "6"))),
            )
        except ValueError:
            max_connections = 6
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(35.0, connect=15.0),
            limits=httpx.Limits(
                max_connections=max_connections,
                max_keepalive_connections=max_connections,
            ),
            follow_redirects=True,
        )
        self._on_request = on_request

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get_token(self, force: bool = False) -> str:
        if not force and self._token and time.time() < self._token_expires_at:
            return self._token

        # Full-history scans use a few workers. Serialize token refreshes so
        # they never create duplicate OAuth requests when a token expires.
        async with self._token_lock:
            if not force and self._token and time.time() < self._token_expires_at:
                return self._token
            try:
                resp = await self._http.post(
                    "https://osu.ppy.sh/oauth/token",
                    json={
                        "client_id": int(self.client_id),
                        "client_secret": self.client_secret,
                        "grant_type": "client_credentials",
                        "scope": "public",
                    },
                    headers={"Accept": "application/json"},
                )
            except (ValueError, httpx.HTTPError) as exc:
                raise OsuApiError(f"Could not authenticate with osu!: {exc}") from exc

            if resp.status_code >= 400:
                raise OsuApiError(
                    f"osu! authentication failed (HTTP {resp.status_code}). "
                    "Check the client ID and secret in Settings."
                )
            data = resp.json()
            token = data.get("access_token")
            if not token:
                raise OsuApiError("osu! authentication returned no access token.")

            ttl = max(min((data.get("expires_in") or 3600) - 60, 21600), 60)
            self._token = token
            self._token_expires_at = time.time() + ttl
            return token

    async def _wait_for_slot(self) -> None:
        async with self._pace_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_at
            if self._last_request_at and elapsed < REQUEST_INTERVAL_S:
                await asyncio.sleep(REQUEST_INTERVAL_S - elapsed)
            self._last_request_at = time.monotonic()

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        token = await self._get_token()
        refreshed = False
        response: httpx.Response | None = None

        for attempt in range(RATE_LIMIT_RETRIES + 1):
            await self._wait_for_slot()
            self.request_count += 1
            if self._on_request:
                self._on_request()
            try:
                response = await self._http.request(
                    method,
                    API_BASE + path,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                        "X-Api-Version": API_VERSION,
                    },
                    **kwargs,
                )
            except httpx.HTTPError as exc:
                if attempt == RATE_LIMIT_RETRIES:
                    raise OsuApiError(f"Network error while contacting osu!: {exc}") from exc
                await asyncio.sleep(min(15.0, 1.5 * (2 ** attempt)))
                continue

            if response.status_code == 401 and not refreshed:
                token = await self._get_token(force=True)
                refreshed = True
                continue

            retryable = response.status_code == 429 or response.status_code >= 500
            if not retryable or attempt == RATE_LIMIT_RETRIES:
                return response

            retry_after = response.headers.get("retry-after")
            try:
                delay = float(retry_after) if retry_after else 0.0
            except ValueError:
                delay = 0.0
            if not delay:
                delay = min(120.0, 2.0 * (2 ** attempt))
            await asyncio.sleep(max(REQUEST_INTERVAL_S, delay) + (0.1 * attempt))

        if response is None:
            raise OsuApiError("osu! did not return a response.")
        return response

    @staticmethod
    def _error(label: str, response: httpx.Response) -> OsuApiError:
        detail = ""
        try:
            body = response.json()
            detail = body.get("error") or body.get("message") or ""
        except Exception:
            pass
        suffix = f": {detail}" if detail else ""
        return OsuApiError(f"{label} failed (HTTP {response.status_code}){suffix}")

    async def user(self, user_id: str) -> dict[str, Any]:
        resp = await self._request("GET", f"/users/{user_id}")
        if resp.status_code >= 400:
            raise self._error("User lookup", resp)
        return resp.json()

    async def most_played(self, user_id: str, offset: int = 0,
                          limit: int = 100) -> list[dict[str, Any]]:
        resp = await self._request(
            "GET",
            f"/users/{user_id}/beatmapsets/most_played",
            params={
                "limit": min(100, max(1, int(limit))),
                "offset": max(0, int(offset)),
            },
        )
        if resp.status_code >= 400:
            raise self._error("Play-history lookup", resp)
        data = resp.json()
        return data if isinstance(data, list) else []

    async def passed_beatmaps(
        self,
        user_id: str,
        beatmapset_ids: list[int],
        ruleset: str,
    ) -> set[int]:
        """Return beatmap IDs with at least one API-indexed stable pass.

        Callers use this as a correctness-preserving batch prefilter and fall
        back to normal per-map score lookups if the endpoint is unavailable.
        """
        unique_ids: list[int] = []
        for raw in beatmapset_ids:
            try:
                value = int(raw)
            except (TypeError, ValueError):
                continue
            if value > 0 and value not in unique_ids:
                unique_ids.append(value)
        unique_ids.sort()
        if not unique_ids:
            return set()
        if ruleset not in RULESET_IDS:
            raise OsuApiError(f"Unknown ruleset for stable-pass lookup: {ruleset}")

        params: list[tuple[str, Any]] = [
            ("beatmapset_ids[]", value) for value in unique_ids
        ]
        params.extend(
            [
                ("exclude_converts", "false"),
                ("is_legacy", "true"),
                ("no_diff_reduction", "false"),
                ("ruleset_id", RULESET_IDS[ruleset]),
            ]
        )
        resp = await self._request(
            "GET",
            f"/users/{user_id}/beatmaps-passed",
            params=params,
        )
        if resp.status_code >= 400:
            raise self._error(f"Stable-pass index lookup for {ruleset}", resp)
        data = resp.json()
        rows = data.get("beatmaps_passed") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise OsuApiError("Stable-pass index returned an unexpected response.")

        result: set[int] = set()
        for beatmap in rows:
            if not isinstance(beatmap, dict) or beatmap.get("id") is None:
                continue
            try:
                result.add(int(beatmap["id"]))
            except (TypeError, ValueError):
                continue
        return result

    async def recent_scores(self, user_id: str, ruleset: str,
                            offset: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        resp = await self._request(
            "GET",
            f"/users/{user_id}/scores/recent",
            params={
                # The API's legacy-only filter is the authoritative client
                # prefilter: it excludes scores submitted by osu!lazer.
                "legacy_only": 1,
                "include_fails": 0,
                "mode": ruleset,
                "limit": limit,
                "offset": offset,
            },
        )
        if resp.status_code >= 400:
            raise self._error(f"Recent-score lookup for {ruleset}", resp)
        data = resp.json()
        return data if isinstance(data, list) else []

    async def scores_for_beatmap(self, beatmap_id: int, user_id: str,
                                 ruleset: str | None = None) -> list[dict[str, Any]]:
        # Ask osu! for legacy scores only, then verify each returned row.
        params: dict[str, Any] = {"legacy_only": 1}
        if ruleset:
            params["ruleset"] = ruleset
        resp = await self._request(
            "GET", f"/beatmaps/{beatmap_id}/scores/users/{user_id}/all", params=params
        )
        if resp.status_code == 404:
            return []
        if resp.status_code >= 400:
            raise self._error(f"Score lookup for beatmap {beatmap_id}", resp)
        data = resp.json()
        return data.get("scores") or []

    async def beatmap(self, beatmap_id: int) -> dict[str, Any]:
        resp = await self._request("GET", f"/beatmaps/{beatmap_id}")
        if resp.status_code >= 400:
            raise self._error(f"Beatmap lookup for {beatmap_id}", resp)
        return resp.json()

    async def score(self, score_id: str, ruleset: str | None = None) -> dict[str, Any]:
        paths: list[str] = []
        if ruleset in RULESETS:
            paths.append(f"/scores/{ruleset}/{score_id}")
        paths.append(f"/scores/{score_id}")
        if ruleset is None:
            paths.extend(f"/scores/{mode}/{score_id}" for mode in RULESETS)

        seen: set[str] = set()
        last_response: httpx.Response | None = None
        for path in paths:
            if path in seen:
                continue
            seen.add(path)
            resp = await self._request("GET", path)
            last_response = resp
            if resp.status_code == 404:
                continue
            if resp.status_code >= 400:
                raise self._error("Score lookup", resp)
            data = resp.json()
            if isinstance(data, dict) and isinstance(data.get("score"), dict):
                data = data["score"]
            if isinstance(data, dict):
                return data

        if last_response is not None:
            raise OsuApiError(
                "That score could not be found. Paste the full osu! score URL, "
                "especially for older stable scores."
            )
        raise OsuApiError("That score could not be found.")

    async def star_rating(self, beatmap_id: int, mods: list[Any], ruleset: str,
                          fallback: float | None = None) -> float:
        normalized = normalize_mods(mods)
        key = (beatmap_id, ruleset or "", canonical_mods_key(normalized))
        if key in self._sr_cache:
            return self._sr_cache[key]

        payload: dict[str, Any] = {"mods": normalized}
        if ruleset:
            payload["ruleset"] = ruleset
        resp = await self._request(
            "POST", f"/beatmaps/{beatmap_id}/attributes", json=payload
        )
        if 200 <= resp.status_code < 300:
            star_rating = (resp.json().get("attributes") or {}).get("star_rating")
            if star_rating is not None:
                value = float(star_rating)
                self._sr_cache[key] = value
                return value
        if fallback is not None:
            return float(fallback)
        raise self._error(f"Difficulty calculation for beatmap {beatmap_id}", resp)


def normalize_mods(mods: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for mod in mods or []:
        if isinstance(mod, str):
            out.append({"acronym": mod})
        elif isinstance(mod, dict) and mod.get("acronym"):
            entry: dict[str, Any] = {"acronym": str(mod["acronym"])}
            if mod.get("settings"):
                entry["settings"] = mod["settings"]
            out.append(entry)
    return out


def canonical_mods_key(mods: list[Any] | None) -> str:
    normalized = normalize_mods(mods)
    normalized.sort(key=lambda mod: (mod.get("acronym", ""), json.dumps(mod, sort_keys=True)))
    return json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def mod_acronyms(mods: list[Any] | None) -> list[str]:
    return [mod["acronym"] for mod in normalize_mods(mods)]


def gameplay_mod_acronyms(mods: list[Any] | None) -> list[str]:
    """Return selected gameplay mods without the stable-client CL marker."""
    return [value for value in mod_acronyms(mods) if value != CLASSIC_MOD_ACRONYM]


def has_classic_mod(score: dict[str, Any] | None) -> bool:
    return bool(score) and CLASSIC_MOD_ACRONYM in mod_acronyms(score.get("mods") or [])


def has_legacy_score_marker(score: dict[str, Any] | None) -> bool:
    # The API documents legacy_score_id as present only on scores set in stable.
    return bool(score) and score.get("legacy_score_id") is not None


def is_stable_score(score: dict[str, Any] | None) -> bool:
    """Return whether osu!'s score metadata proves this was set in stable.

    Classic is user-selectable in lazer, so CL alone is not client proof. The
    non-null legacy score ID is the hard gate; stable_score_mods() then makes
    the CL marker explicit and consistent in locally stored score data.
    """
    return has_legacy_score_marker(score)


def stable_score_mods(score: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Normalize score mods and guarantee a CL marker for verified stable rows."""
    normalized = normalize_mods((score or {}).get("mods") or [])
    if is_stable_score(score) and CLASSIC_MOD_ACRONYM not in mod_acronyms(normalized):
        normalized.append({"acronym": CLASSIC_MOD_ACRONYM})
    return normalized


def is_passed(score: dict[str, Any] | None) -> bool:
    if not score:
        return False
    if isinstance(score.get("passed"), bool):
        return bool(score["passed"])
    return str(score.get("rank", "")).upper() != "F"


def ruleset_of(score: dict[str, Any], fallback_ruleset: str | None = None) -> str:
    for key in ("ruleset_id", "mode_int"):
        if score.get(key) is not None:
            try:
                index = int(score[key])
                if 0 <= index < len(RULESETS):
                    return RULESETS[index]
            except (TypeError, ValueError):
                pass
    for key in ("ruleset", "mode"):
        value = score.get(key)
        if value in RULESETS:
            return value
    return fallback_ruleset or "osu"


def comparable_score_value(score: dict[str, Any]) -> int:
    for key in ("total_score", "score", "legacy_total_score"):
        value = score.get(key)
        if isinstance(value, (int, float)):
            return int(value)
    return 0


def score_timestamp_value(score: dict[str, Any]) -> str | None:
    return score.get("ended_at") or score.get("created_at")


def parse_score_reference(value: str, ruleset: str | None = None) -> tuple[str, str | None]:
    raw = str(value or "").strip()
    if not raw:
        raise OsuApiError("Paste a score URL or score ID.")

    match = re.search(r"/scores/(?:(osu|taiko|fruits|mania)/)?(\d+)", raw, re.IGNORECASE)
    if match:
        mode = match.group(1).lower() if match.group(1) else ruleset
        return match.group(2), mode
    if re.fullmatch(r"\d+", raw):
        return raw, ruleset
    raise OsuApiError(
        "That does not look like a score link. Expected something like "
        "https://osu.ppy.sh/scores/osu/1234567890."
    )
