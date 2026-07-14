"""Regression tests for Peak Finder's local data and sync helpers."""

from __future__ import annotations

import asyncio
import atexit
import csv
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

_TEST_DATA = tempfile.mkdtemp(prefix="peak-finder-tests-")
os.environ["PEAK_FINDER_DATA_DIR"] = _TEST_DATA
atexit.register(lambda: shutil.rmtree(_TEST_DATA, ignore_errors=True))

from backend import db, main, portability, scanner  # noqa: E402
from backend.stable_rank import stable_grade  # noqa: E402
from backend.osu_client import (  # noqa: E402
    OsuApiError,
    OsuClient,
    canonical_mods_key,
    gameplay_mod_acronyms,
    is_stable_score,
    parse_score_reference,
    stable_score_mods,
)


def score_record(key: str, stars: float, *, manual: bool = False) -> dict:
    mods = [{"acronym": "CL"}]
    return {
        "score_key": key,
        "score_id": key.rsplit(":", 1)[-1],
        "beatmap_id": 123,
        "user_id": "42",
        "ruleset": "osu",
        "mods": mods,
        "mods_key": canonical_mods_key(mods),
        "star_rating": stars,
        "pp": 500.0,
        "accuracy": 0.98,
        "max_combo": 1000,
        "rank_grade": "A",
        "rank_source": "stable-statistics",
        "statistics": {"great": 90, "ok": 10, "meh": 0, "miss": 0},
        "score_value": int(stars * 1_000_000),
        "ended_at": "2026-07-01T12:00:00+00:00",
        "source": "manual" if manual else "recent",
        "manual": manual,
        "is_stable": True,
    }


class CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        db.init_db()

    def setUp(self) -> None:
        db.reset_library(keep_difficulty_cache=False)
        db.set_state("needs_full_refresh", False)
        db.set_state("history_prefilter_enabled", False)
        db.upsert_beatmap(
            {
                "beatmap_id": 123,
                "beatmapset_id": 456,
                "title": "Test Map",
                "artist": "Test Artist",
                "difficulty_name": "Peak",
                "ruleset": "osu",
                "playcount": 4,
                "ranked_status": "ranked",
                "nomod_star_rating": 8.5,
                "cover_url": None,
            }
        )

    def test_score_reference_parsing(self) -> None:
        self.assertEqual(
            parse_score_reference("https://osu.ppy.sh/scores/mania/123456"),
            ("123456", "mania"),
        )
        self.assertEqual(parse_score_reference("987654", "osu"), ("987654", "osu"))

    def test_score_key_prefers_legacy_score_id(self) -> None:
        score = {"id": 999, "best_id": 111, "legacy_score_id": 222}
        self.assertEqual(scanner._score_key(score, "osu", 123), "osu:222")

    def test_standard_maps_check_enabled_conversion_rulesets(self) -> None:
        self.assertEqual(
            scanner._rulesets_for_beatmap(
                "osu", {"osu", "taiko", "fruits", "mania"}
            ),
            ["osu", "taiko", "fruits", "mania"],
        )
        self.assertEqual(
            scanner._rulesets_for_beatmap("taiko", {"osu", "taiko"}),
            ["taiko"],
        )
        self.assertEqual(
            scanner._rulesets_for_beatmap("mania", {"osu"}),
            [],
        )

    def test_stable_score_uses_authoritative_legacy_marker(self) -> None:
        self.assertTrue(
            is_stable_score({"legacy_score_id": 123, "mods": [{"acronym": "CL"}]})
        )
        self.assertTrue(
            is_stable_score({"legacy_score_id": 123, "mods": [{"acronym": "HD"}]})
        )
        self.assertFalse(
            is_stable_score({"legacy_score_id": None, "mods": [{"acronym": "CL"}]})
        )
        self.assertFalse(is_stable_score(None))

    def test_verified_stable_mods_always_include_classic_marker(self) -> None:
        self.assertEqual(
            stable_score_mods({"legacy_score_id": 123, "mods": [{"acronym": "HD"}]}),
            [{"acronym": "HD"}, {"acronym": "CL"}],
        )
        self.assertEqual(
            stable_score_mods({"legacy_score_id": 123, "mods": [{"acronym": "CL"}]}),
            [{"acronym": "CL"}],
        )
        self.assertEqual(
            stable_score_mods({"legacy_score_id": None, "mods": [{"acronym": "CL"}]}),
            [{"acronym": "CL"}],
        )

    def test_gameplay_mods_hide_classic_transport_marker(self) -> None:
        self.assertEqual(
            gameplay_mod_acronyms([{"acronym": "CL"}, {"acronym": "HD"}]),
            ["HD"],
        )
        self.assertEqual(gameplay_mod_acronyms([{"acronym": "CL"}]), [])

    def test_score_records_normalize_classic_and_reject_lazer(self) -> None:
        class FakeClient:
            def __init__(self) -> None:
                self.calls = []

            async def star_rating(self, beatmap_id, mods, ruleset):
                self.calls.append((beatmap_id, mods, ruleset))
                return 9.6

        client = FakeClient()
        meta = {
            "beatmap_id": 123,
            "ruleset": "osu",
            "nomod_star_rating": 8.5,
        }
        config = {"rulesets": ["osu"], "exclude_no_fail": True}
        scores = [
            {
                "legacy_score_id": 500,
                "user_id": 42,
                "ruleset_id": 0,
                "mods": [{"acronym": "HD"}],
                "passed": True,
                "rank": "A",
                "accuracy": 0.91,
                "statistics": {"great": 820, "ok": 160, "meh": 10, "miss": 10},
                "ended_at": "2026-07-01T12:00:00+00:00",
                "total_score": 1_000_000,
            },
            {
                "legacy_score_id": None,
                "id": 900,
                "user_id": 42,
                "ruleset_id": 0,
                "mods": [{"acronym": "CL"}],
                "passed": True,
                "rank": "A",
                "ended_at": "2026-07-01T12:05:00+00:00",
                "total_score": 1_100_000,
            },
        ]
        records = asyncio.run(
            scanner._score_records(
                client, scores, meta, config, source="recent", manual=False
            )
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(
            records[0]["mods"],
            [{"acronym": "HD"}, {"acronym": "CL"}],
        )
        self.assertEqual(records[0]["score_key"], "osu:500")
        self.assertEqual(len(client.calls), 0)
        self.assertEqual(records[0]["star_rating"], 8.5)
        self.assertEqual(records[0]["rank_grade"], "B")
        self.assertEqual(records[0]["rank_source"], "stable-statistics")
        self.assertEqual(records[0]["statistics"]["great"], 820)

    def test_stable_grade_uses_legacy_hit_ratios_not_lazer_accuracy(self) -> None:
        grade, source = stable_grade(
            "osu",
            0.91,
            {"great": 820, "ok": 160, "meh": 10, "miss": 10},
            [{"acronym": "CL"}],
        )
        self.assertEqual((grade, source), ("B", "stable-statistics"))

    def test_stable_grade_supports_silver_and_mode_thresholds(self) -> None:
        self.assertEqual(
            stable_grade("osu", 1.0, {"great": 1000}, [{"acronym": "HD"}]),
            ("XH", "stable-statistics"),
        )
        self.assertEqual(
            stable_grade("taiko", 0.96, {"great": 950, "ok": 50, "miss": 0}, []),
            ("S", "stable-statistics"),
        )
        self.assertEqual(stable_grade("fruits", 0.95, {}, []), ("A", "stable-accuracy"))
        self.assertEqual(stable_grade("mania", 0.91, {}, []), ("A", "stable-accuracy"))

    def test_mod_exclusions_are_independent(self) -> None:
        easy = {"mods": [{"acronym": "EZ"}]}
        half_time = {"mods": [{"acronym": "HT"}]}
        no_fail = {"mods": [{"acronym": "NF"}]}
        config = {"exclude_no_fail": False, "exclude_easy": True, "exclude_half_time": False}
        self.assertEqual(scanner._excluded_mod_reason(easy, config), "Easy play")
        self.assertIsNone(scanner._excluded_mod_reason(half_time, config))
        self.assertIsNone(scanner._excluded_mod_reason(no_fail, config))

    def test_enabling_easy_exclusion_only_removes_easy_rows(self) -> None:
        rows = []
        for key, acronym in (("osu:ez", "EZ"), ("osu:ht", "HT"), ("osu:nf", "NF"), ("osu:nm", None)):
            row = score_record(key, 9.4)
            row["mods"] = ([{"acronym": acronym}] if acronym else []) + [{"acronym": "CL"}]
            row["mods_key"] = canonical_mods_key(row["mods"])
            db.upsert_score(row)
            rows.append(row)
        db.save_settings({"exclude_no_fail": False, "exclude_easy": False, "exclude_half_time": False})
        db.set_state("first_scan_completed", True)
        db.set_state("needs_full_refresh", False)

        asyncio.run(main.update_settings(main.SettingsPayload(exclude_easy=True)))

        keys = {row["score_key"] for row in db.all_passes(0, view="all")}
        self.assertEqual(keys, {"osu:ht", "osu:nf", "osu:nm"})
        self.assertFalse(db.get_state("needs_full_refresh", False))

    def test_reenabling_easy_scores_requests_cached_history_refresh(self) -> None:
        db.save_settings({"exclude_easy": True})
        db.set_state("first_scan_completed", True)
        db.set_state("needs_full_refresh", False)
        asyncio.run(main.update_settings(main.SettingsPayload(exclude_easy=False)))
        self.assertTrue(db.get_state("needs_full_refresh", False))

    def test_plain_stable_score_reuses_native_base_rating(self) -> None:
        class FakeClient:
            async def star_rating(self, *_args, **_kwargs):
                raise AssertionError("No-mod stable score should not request attributes")

        score = {
            "legacy_score_id": 700,
            "user_id": 42,
            "ruleset_id": 0,
            "mods": [],
            "passed": True,
            "rank": "A",
            "ended_at": "2026-07-01T12:00:00+00:00",
            "total_score": 1_000_000,
        }
        records = asyncio.run(
            scanner._score_records(
                FakeClient(),
                [score],
                {"beatmap_id": 123, "ruleset": "osu", "nomod_star_rating": 8.5},
                {"rulesets": ["osu"], "exclude_no_fail": True},
                source="full",
                manual=False,
            )
        )
        self.assertEqual(records[0]["star_rating"], 8.5)
        self.assertEqual(records[0]["mods"], [{"acronym": "CL"}])
        self.assertEqual(
            db.get_difficulty(123, "osu", canonical_mods_key([{"acronym": "CL"}])),
            8.5,
        )

    def test_database_rejects_unverified_scores(self) -> None:
        record = score_record("osu:bad", 9.3)
        record["is_stable"] = False
        with self.assertRaisesRegex(ValueError, "verified osu!stable"):
            db.upsert_score(record)

    def test_peak_selection_and_manual_preservation(self) -> None:
        db.upsert_score(score_record("osu:1", 9.2, manual=True))
        db.replace_auto_scores_for_beatmap(123, [score_record("osu:2", 9.0)])
        peak = db.all_passes(0, view="peaks")[0]
        self.assertEqual(peak["score_key"], "osu:1")
        self.assertTrue(peak["manual"])
        self.assertTrue(peak["is_stable"])

        db.replace_auto_scores_for_beatmap(123, [score_record("osu:3", 9.8)])
        peak = db.all_passes(0, view="peaks")[0]
        self.assertEqual(peak["score_key"], "osu:3")
        self.assertFalse(peak["manual"])
        self.assertEqual(len(db.all_passes(0, view="all")), 2)

    def test_converted_mode_peak_uses_score_ruleset(self) -> None:
        standard = score_record("osu:20", 9.2)
        converted = score_record("taiko:21", 10.4)
        converted["ruleset"] = "taiko"
        db.upsert_score(standard)
        db.upsert_score(converted)

        peak = db.all_passes(0, view="peaks")[0]
        self.assertEqual(peak["score_key"], "taiko:21")
        self.assertEqual(peak["ruleset"], "taiko")
        self.assertEqual(db.summary(0)["top_pass"]["ruleset"], "taiko")

    def test_ruleset_refresh_preserves_other_mode_scores(self) -> None:
        standard = score_record("osu:30", 9.1)
        converted = score_record("taiko:31", 9.8)
        converted["ruleset"] = "taiko"
        db.upsert_score(standard)
        db.upsert_score(converted)

        replacement = score_record("osu:32", 10.0)
        db.replace_auto_scores_for_beatmap_ruleset(123, "osu", [replacement])
        rows = {row["score_key"] for row in db.all_passes(0, view="all")}
        self.assertEqual(rows, {"osu:32", "taiko:31"})

    def test_removing_mode_is_applied_locally_without_history_refresh(self) -> None:
        standard = score_record("osu:40", 9.1)
        converted = score_record("taiko:41", 9.8)
        converted["ruleset"] = "taiko"
        db.upsert_score(standard)
        db.upsert_score(converted)
        db.save_settings({"rulesets": ["osu", "taiko"]})
        db.set_state("first_scan_completed", True)
        db.set_state("needs_full_refresh", False)

        asyncio.run(main.update_settings(main.SettingsPayload(rulesets=["osu"])))

        rows = {row["score_key"] for row in db.all_passes(0, view="all")}
        self.assertEqual(rows, {"osu:40"})
        self.assertFalse(db.get_state("needs_full_refresh", False))

    def test_exact_no_pass_clear_preserves_manual_backfill(self) -> None:
        manual = score_record("osu:manual", 9.2, manual=True)
        automatic = score_record("osu:auto", 9.4, manual=False)
        db.upsert_score(manual)
        db.upsert_score(automatic)
        db.clear_auto_scores_for_beatmap_rulesets([(123, "osu")])
        rows = db.all_passes(0, view="all")
        self.assertEqual([row["score_key"] for row in rows], ["osu:manual"])

    def test_zero_star_threshold_is_preserved(self) -> None:
        db.save_settings({"min_star_rating": 0})
        self.assertEqual(db.get_settings()["min_star_rating"], 0.0)

    def test_clear_scores_removes_stale_manual_and_auto_rows(self) -> None:
        db.upsert_score(score_record("osu:10", 9.1, manual=True))
        db.upsert_score(score_record("osu:11", 9.4, manual=False))
        db.clear_scores_for_beatmap(123)
        self.assertEqual(db.all_passes(0, view="all"), [])
        self.assertEqual(db.all_passes(0, view="peaks"), [])

    def test_difficulty_cache_round_trip(self) -> None:
        key = canonical_mods_key([{"acronym": "DT"}])
        self.assertIsNone(db.get_difficulty(123, "osu", key))
        db.set_difficulty(123, "osu", key, 9.75)
        self.assertAlmostEqual(db.get_difficulty(123, "osu", key), 9.75)
        db.set_difficulty(123, "osu", key, 10.05)
        self.assertAlmostEqual(db.get_difficulty(123, "osu", key), 10.05)

    def test_raising_threshold_does_not_require_history_rebuild(self) -> None:
        db.save_settings(
            {
                "min_star_rating": 9.0,
                "rulesets": ["osu"],
                "ranked_only": True,
                "exclude_no_fail": True,
            }
        )
        db.set_state("first_scan_completed", True)
        db.set_state("history_prefilter_enabled", True)
        db.set_state("history_prefilter_floor", scanner.prefilter_floor(9.0))
        db.set_state("needs_full_refresh", False)
        asyncio.run(main.update_settings(main.SettingsPayload(min_star_rating=10.0)))
        self.assertFalse(db.get_state("needs_full_refresh", False))

    def test_lowering_threshold_after_prefilter_requests_refresh(self) -> None:
        db.save_settings({"min_star_rating": 9.0, "fast_prefilter": True})
        db.set_state("first_scan_completed", True)
        db.set_state("history_prefilter_enabled", True)
        db.set_state("history_prefilter_floor", scanner.prefilter_floor(9.0))
        db.set_state("needs_full_refresh", False)
        asyncio.run(main.update_settings(main.SettingsPayload(min_star_rating=8.0)))
        self.assertTrue(db.get_state("needs_full_refresh", False))

    def test_lowering_threshold_needs_no_refresh_when_no_maps_were_prefiltered(self) -> None:
        db.save_settings({"min_star_rating": 6.0, "fast_prefilter": True})
        db.set_state("first_scan_completed", True)
        db.set_state("history_prefilter_enabled", True)
        db.set_state("history_prefilter_floor", 0.0)
        db.set_state("needs_full_refresh", False)
        asyncio.run(main.update_settings(main.SettingsPayload(min_star_rating=5.0)))
        self.assertFalse(db.get_state("needs_full_refresh", False))

    def test_disabling_low_star_prefilter_requests_exhaustive_refresh(self) -> None:
        db.save_settings({"min_star_rating": 9.0, "fast_prefilter": True})
        db.set_state("first_scan_completed", True)
        db.set_state("history_prefilter_enabled", True)
        db.set_state("history_prefilter_floor", scanner.prefilter_floor(9.0))
        db.set_state("needs_full_refresh", False)
        asyncio.run(main.update_settings(main.SettingsPayload(fast_prefilter=False)))
        self.assertTrue(db.get_state("needs_full_refresh", False))

    def test_practical_prefilter_floor(self) -> None:
        self.assertEqual(scanner.prefilter_floor(9.0), 3.5)
        self.assertEqual(scanner.prefilter_floor(10.0), 4.0)
        self.assertEqual(scanner.prefilter_floor(0.0), 0.0)

    def test_phase_eta_uses_api_paced_workload(self) -> None:
        estimate = scanner._phase_eta_seconds(10_000, 0, phase_started=0.0,
            request_count=0, request_count_start=0, initial_request_factor=1.15)
        self.assertGreater(estimate, 3 * 60 * 60)
        self.assertLess(estimate, 4 * 60 * 60)

    def test_pass_index_splits_request_size_failures(self) -> None:
        class FakeClient:
            request_count = 0

            async def passed_beatmaps(self, _user_id, beatmapset_ids, _ruleset):
                self.request_count += 1
                if len(beatmapset_ids) > 1:
                    raise OsuApiError("Stable-pass lookup failed (HTTP 414)")
                return {beatmapset_ids[0] + 1000}

        client = FakeClient()
        passed, covered, errors = asyncio.run(
            scanner._query_passed_batch(client, "42", [10, 11, 12], "osu")
        )
        self.assertEqual(covered, {10, 11, 12})
        self.assertEqual(passed, {1010, 1011, 1012})
        self.assertEqual(errors, [])
        self.assertGreater(client.request_count, 3)

    def test_stable_pass_index_tracks_only_successfully_covered_sets(self) -> None:
        class FakeClient:
            def __init__(self) -> None:
                self.calls = []

            async def passed_beatmaps(self, user_id, beatmapset_ids, ruleset):
                self.calls.append((user_id, beatmapset_ids, ruleset))
                return {123} if ruleset == "osu" else set()

        candidates = [
            ({"beatmap_id": 123, "beatmapset_id": 456}, 2, ["osu", "taiko"]),
            ({"beatmap_id": 124, "beatmapset_id": 457}, 1, ["osu"]),
        ]
        with patch.object(db, "should_stop", return_value=False):
            passed, covered, fallback = asyncio.run(
                scanner._collect_stable_pass_index(FakeClient(), "42", candidates)
            )
        self.assertEqual(passed["osu"], {123})
        self.assertEqual(covered["osu"], {456, 457})
        self.assertEqual(covered["taiko"], {456})
        self.assertEqual(fallback, [])

    def test_stable_pass_index_failure_falls_back_without_coverage(self) -> None:
        class FakeClient:
            async def passed_beatmaps(self, *_args, **_kwargs):
                raise OsuApiError("not available")

        candidates = [({"beatmap_id": 123, "beatmapset_id": 456}, 2, ["osu"])]
        with patch.object(db, "should_stop", return_value=False):
            passed, covered, fallback = asyncio.run(
                scanner._collect_stable_pass_index(FakeClient(), "42", candidates)
            )
        self.assertEqual(passed["osu"], set())
        self.assertEqual(covered["osu"], set())
        self.assertEqual(fallback, ["osu"])

    def test_passed_beatmap_client_uses_legacy_batch_filters(self) -> None:
        class Response:
            status_code = 200

            @staticmethod
            def json():
                return {"beatmaps_passed": [{"id": 123}, {"id": "124"}]}

        client = OsuClient("1", "secret")
        captured = {}

        async def fake_request(method, path, **kwargs):
            captured.update({"method": method, "path": path, **kwargs})
            return Response()

        client._request = fake_request  # type: ignore[method-assign]
        try:
            result = asyncio.run(client.passed_beatmaps("42", [456, 457], "osu"))
        finally:
            asyncio.run(client.aclose())
        self.assertEqual(result, {123, 124})
        self.assertIn(("beatmapset_ids[]", 456), captured["params"])
        self.assertIn(("is_legacy", "true"), captured["params"])
        self.assertIn(("no_diff_reduction", "false"), captured["params"])

    def test_csv_export_is_written_by_backend(self) -> None:
        db.upsert_score(score_record("osu:csv", 9.4))
        with tempfile.TemporaryDirectory(prefix="peak-finder-downloads-") as folder:
            with patch.dict(os.environ, {"PEAK_FINDER_DOWNLOAD_DIR": folder}):
                result = portability.save_csv("all")
            path = Path(result["path"])
            self.assertTrue(path.is_file())
            self.assertEqual(result["rows"], 1)
            self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_csv_star_rating_is_floored_to_one_decimal(self) -> None:
        db.upsert_score(score_record("osu:csv-floor", 10.97))
        with tempfile.TemporaryDirectory(prefix="peak-finder-downloads-") as folder:
            with patch.dict(os.environ, {"PEAK_FINDER_DOWNLOAD_DIR": folder}):
                result = portability.save_csv("all")
            with Path(result["path"]).open("r", encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
        self.assertEqual(row["star_rating"], "10.9")
        self.assertEqual(row["star_rating_exact"], "10.97")
        self.assertEqual(row["rank_source"], "stable-statistics")

    def test_html_report_is_written_by_backend(self) -> None:
        document = "<!doctype html><html><head><meta charset='utf-8'></head><body><h1>Peak Finder</h1></body></html>"
        with tempfile.TemporaryDirectory(prefix="peak-finder-downloads-") as folder:
            with patch.dict(os.environ, {"PEAK_FINDER_DOWNLOAD_DIR": folder}):
                result = portability.save_html_report(document, 12)
            path = Path(result["path"])
            self.assertTrue(path.is_file())
            self.assertEqual(path.suffix, ".html")
            self.assertEqual(result["rows"], 12)
            self.assertEqual(path.read_text(encoding="utf-8"), document)

    def test_html_report_rejects_incomplete_payload(self) -> None:
        with self.assertRaisesRegex(ValueError, "complete HTML document"):
            portability.save_html_report("<section>not a document</section>", 0)

    def test_csv_export_falls_back_when_downloads_is_unavailable(self) -> None:
        db.upsert_score(score_record("osu:csv-fallback", 9.4))
        with tempfile.TemporaryDirectory(prefix="peak-finder-fallback-") as folder:
            fallback = Path(folder)
            with (
                patch.object(portability, "downloads_dir", side_effect=OSError("blocked")),
                patch.object(portability, "fallback_exports_dir", return_value=fallback),
            ):
                result = portability.save_csv("all")
        self.assertFalse(result["saved_to_downloads"])
        self.assertEqual(Path(result["path"]).parent, fallback)

    def test_portable_backup_round_trip_keeps_history_and_cache(self) -> None:
        db.save_settings(
            {
                "osu_client_id": "123",
                "osu_client_secret": "private-secret",
                "osu_user_id": "42",
            }
        )
        db.upsert_score(score_record("osu:backup", 9.8))
        db.set_difficulty(123, "osu", canonical_mods_key([{"acronym": "DT"}]), 10.1)
        with tempfile.TemporaryDirectory(prefix="peak-finder-downloads-") as folder:
            with patch.dict(os.environ, {"PEAK_FINDER_DOWNLOAD_DIR": folder}):
                exported = portability.create_backup("1.0.0")
                archive_path = Path(exported["path"])
                payload = archive_path.read_bytes()
                with zipfile.ZipFile(archive_path) as bundle:
                    portable_db = Path(folder) / "inspect-portable.db"
                    portable_db.write_bytes(
                        bundle.read(portability.BACKUP_DATABASE_NAME)
                    )
                with sqlite3.connect(portable_db) as connection:
                    secret = connection.execute(
                        "SELECT value FROM settings WHERE key='osu_client_secret'"
                    ).fetchone()[0]
                self.assertEqual(secret, '""')
                db.reset_library(keep_difficulty_cache=False)
                restored = portability.restore_backup(payload, exported["filename"])
        self.assertEqual(restored["scores"], 1)
        self.assertEqual(restored["difficulty_cache"], 1)
        self.assertTrue(restored["credentials_preserved"])
        self.assertEqual(db.all_passes(0, view="all")[0]["score_key"], "osu:backup")

    def test_recent_feed_reports_safety_cap(self) -> None:
        now = datetime.now(timezone.utc)

        class FakeClient:
            async def recent_scores(self, user_id, ruleset, offset=0, limit=100):
                return [
                    {
                        "id": offset + index + 1,
                        "beatmap_id": 123,
                        "ended_at": (now - timedelta(minutes=index)).isoformat(),
                    }
                    for index in range(limit)
                ]

        with (
            patch.object(scanner, "RECENT_MAX_PAGES", 2),
            patch.object(scanner, "RECENT_PAGE_SIZE", 3),
            patch.object(db, "should_stop", return_value=False),
        ):
            rows, truncated = asyncio.run(
                scanner._recent_pages(FakeClient(), "42", "osu", now - timedelta(days=1))
            )
        self.assertEqual(len(rows), 6)
        self.assertTrue(truncated)


if __name__ == "__main__":
    unittest.main()
