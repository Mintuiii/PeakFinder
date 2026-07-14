"""osu!stable grade calculation helpers.

The API's modern ``rank`` field follows lazer grading even for legacy scores.
Peak Finder therefore derives the displayed stable grade from the score's
statistics (osu!/taiko) or stable accuracy thresholds (catch/mania).
"""

from __future__ import annotations

from typing import Any, Mapping

SILVER_MODS = frozenset({"HD", "FL", "FI"})


def _count(statistics: Mapping[str, Any] | None, *keys: str) -> int:
    data = statistics or {}
    for key in keys:
        if key in data and data[key] is not None:
            try:
                return max(0, int(data[key]))
            except (TypeError, ValueError):
                continue
    return 0


def _mod_acronyms(mods: list[Any] | None) -> set[str]:
    values: set[str] = set()
    for mod in mods or []:
        if isinstance(mod, str):
            values.add(mod.upper())
        elif isinstance(mod, dict) and mod.get("acronym"):
            values.add(str(mod["acronym"]).upper())
    return values


def _silverize(rank: str, mods: list[Any] | None) -> str:
    if not (_mod_acronyms(mods) & SILVER_MODS):
        return rank
    if rank == "X":
        return "XH"
    if rank == "S":
        return "SH"
    return rank


def _accuracy_fraction(accuracy: Any) -> float | None:
    try:
        value = float(accuracy)
    except (TypeError, ValueError):
        return None
    if not value >= 0:
        return None
    if value > 1.000001:
        value /= 100.0
    return min(1.0, value)


def stable_grade(
    ruleset: str,
    accuracy: Any,
    statistics: Mapping[str, Any] | None,
    mods: list[Any] | None = None,
) -> tuple[str | None, str | None]:
    """Return ``(grade, source)`` using osu!stable grading rules.

    ``source`` is persisted so old rows that only have the API's lazer grade
    can be kept visibly distinct until a score refresh supplies statistics.
    """
    mode = str(ruleset or "osu")

    if mode == "osu":
        great = _count(statistics, "great", "count_300")
        ok = _count(statistics, "ok", "count_100")
        meh = _count(statistics, "meh", "count_50")
        miss = _count(statistics, "miss", "count_miss")
        total = great + ok + meh + miss
        if total <= 0:
            return None, None
        great_ratio = great / total
        meh_ratio = meh / total
        if great == total:
            rank = "X"
        elif great_ratio > 0.90 and meh_ratio <= 0.01 and miss == 0:
            rank = "S"
        elif (great_ratio > 0.80 and miss == 0) or great_ratio > 0.90:
            rank = "A"
        elif (great_ratio > 0.70 and miss == 0) or great_ratio > 0.80:
            rank = "B"
        elif great_ratio > 0.60:
            rank = "C"
        else:
            rank = "D"
        return _silverize(rank, mods), "stable-statistics"

    if mode == "taiko":
        great = _count(statistics, "great", "count_300")
        ok = _count(statistics, "ok", "count_100")
        miss = _count(statistics, "miss", "count_miss")
        total = great + ok + miss
        if total <= 0:
            return None, None
        great_ratio = great / total
        if great == total:
            rank = "X"
        elif great_ratio > 0.90 and miss == 0:
            rank = "S"
        elif (great_ratio > 0.80 and miss == 0) or great_ratio > 0.90:
            rank = "A"
        elif (great_ratio > 0.70 and miss == 0) or great_ratio > 0.80:
            rank = "B"
        elif great_ratio > 0.60:
            rank = "C"
        else:
            rank = "D"
        return _silverize(rank, mods), "stable-statistics"

    acc = _accuracy_fraction(accuracy)
    if acc is None:
        return None, None

    if mode == "fruits":
        if acc >= 1.0 - 1e-12:
            rank = "X"
        elif acc > 0.98:
            rank = "S"
        elif acc > 0.94:
            rank = "A"
        elif acc > 0.90:
            rank = "B"
        elif acc > 0.85:
            rank = "C"
        else:
            rank = "D"
        return _silverize(rank, mods), "stable-accuracy"

    if mode == "mania":
        if acc >= 1.0 - 1e-12:
            rank = "X"
        elif acc > 0.95:
            rank = "S"
        elif acc > 0.90:
            rank = "A"
        elif acc > 0.80:
            rank = "B"
        elif acc > 0.70:
            rank = "C"
        else:
            rank = "D"
        return _silverize(rank, mods), "stable-accuracy"

    return None, None


def normalized_statistics(statistics: Mapping[str, Any] | None) -> dict[str, int]:
    """Return the small, JSON-safe hit-count subset needed for grade repair."""
    data = statistics or {}
    aliases = {
        "great": ("great", "count_300"),
        "ok": ("ok", "count_100"),
        "meh": ("meh", "count_50"),
        "perfect": ("perfect", "count_geki"),
        "good": ("good", "count_katu"),
        "miss": ("miss", "count_miss"),
    }
    result: dict[str, int] = {}
    for output, keys in aliases.items():
        value = _count(data, *keys)
        if value or any(key in data for key in keys):
            result[output] = value
    return result
