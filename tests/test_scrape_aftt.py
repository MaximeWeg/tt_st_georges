import json
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import requests
from scripts.aftt_stats import cli
from scripts.aftt_stats import fetching
from scripts.aftt_stats import reports
from scripts.aftt_stats.parsing import parse_player_page
from scripts.aftt_stats.statistics import calculate_period_statistics


class PlayerParsingTests(unittest.TestCase):
    def test_parse_player_page_extracts_match_and_validates_totals(self):
        page = """
        <div>122065 - Alice Example - B2</div>
        <div>Points actuels 1 200,00</div>
        <div>Points de base 1 190,00</div>
        <div>01/09/2026 - Club Hall</div>
        <div>Bob Opponent</div>
        <div>B2</div>
        <div>3-1</div>
        <div>1500.00 pts</div>
        <div>+10.00 pts</div>
        <div>Total: +10,00 pts</div>
        """

        player = parse_player_page("122065", page)

        self.assertEqual(player["name"], "Alice Example")
        self.assertEqual(player["ranking"], "B2")
        self.assertEqual(player["current_points"], 1200.0)
        self.assertEqual(player["base_points"], 1190.0)
        self.assertEqual(player["match_days"][0]["matches"][0], {
            "opponent": "Bob Opponent",
            "opponent_ranking": "B2",
            "score": "3-1",
            "won": True,
            "opponent_points": 1500.0,
            "points_gained": 10.0,
        })
        self.assertEqual(player["warnings"], [])

    def test_parse_player_page_extracts_aftt_point_update_and_history(self):
        page = """
        <small>Mise à jour : 01/12/26</small>
        <div>122065 - Alice Example - B2</div>
        <div>Points actuels 1 200,00</div>
        <div>Points de base 1 190,00</div>
        <script>
        const historyLabels = ["2026-10-01","2026-11-01","2026-12-01"];
        const historyPoints = [1180,1190,1200];
        </script>
        """

        player = parse_player_page("122065", page)

        self.assertEqual(player["points_updated_on"], "2026-12-01")
        self.assertEqual(
            player["point_history"],
            [
                {"date": "2026-10-01", "points": 1180.0},
                {"date": "2026-11-01", "points": 1190.0},
                {"date": "2026-12-01", "points": 1200.0},
            ],
        )

    def test_parse_zero_point_loss_rendered_as_plus_minus_zero(self):
        page = """
        <div>122065 - Alice Example - B2</div>
        <div>Points actuels 1 200,00</div>
        <div>Points de base 1 200,00</div>
        <div>01/09/2026 - Club Hall</div>
        <div>Bob Opponent</div>
        <div>B2</div>
        <div>0-3</div>
        <div>1500.00 pts</div>
        <div>+-0 pts</div>
        <div>Total: +0 pts</div>
        """

        player = parse_player_page("122065", page)
        match = player["match_days"][0]["matches"][0]

        self.assertEqual(match["won"], False)
        self.assertEqual(match["points_gained"], 0.0)
        self.assertEqual(player["warnings"], [])
        summary = calculate_period_statistics(
            player,
            "2026-09-01",
            "2026-09-30",
        )
        self.assertEqual(summary["matches"], 1)
        self.assertEqual(summary["losses"], 1)
        self.assertEqual(summary["win_ratio"], 0.0)


class PeriodStatisticsTests(unittest.TestCase):
    def test_period_summary_preserves_expected_values(self):
        player = {
            "license": "122065",
            "name": "Alice Example",
            "ranking": "B2",
            "base_points": 1190.0,
            "current_points": 1200.0,
            "match_days": [
                {
                    "date": "2026-09-01",
                    "location": "Club Hall",
                    "matches": [
                        {
                            "won": True,
                            "points_gained": 10.0,
                            "score": "3-1",
                            "opponent": "Bob Opponent",
                            "opponent_ranking": "B2",
                            "opponent_points": 1500.0,
                        }
                    ],
                }
            ],
        }

        summary = calculate_period_statistics(player, "2026-07-01", "2026-12-12")

        self.assertEqual(summary["matches"], 1)
        self.assertEqual(summary["wins"], 1)
        self.assertEqual(summary["starting_points"], 1190.0)
        self.assertEqual(summary["points_taken"], 10.0)
        self.assertEqual(summary["best_performance"]["opponent"], "Bob Opponent")
        self.assertEqual(
            summary["match_events"],
            [
                {
                    "date": "2026-09-01",
                    "location": "Club Hall",
                    "points_gained": 10.0,
                    "matches": 1,
                }
            ],
        )
        self.assertEqual(summary["winning_streak"], 1)
        self.assertIsNone(calculate_period_statistics(player, "2027-01-01", "2027-02-01"))


class MonthlyReportTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.output_directory = Path(self.temporary_directory.name)
        self.config = {
            "club": "L193",
            "club_name": "TT Saint-Georges",
            "seasons": {
                "2026-2027": {
                    "periods": {
                        "first-half": {
                            "label": "First half",
                            "from": "2026-09-01",
                            "to": "2026-12-20",
                            "publication": "2027-01-02",
                        },
                        "second-half": {
                            "label": "Second half",
                            "from": "2027-01-01",
                            "to": "2027-04-25",
                            "publication": "2027-05-02",
                        },
                        "total": {
                            "label": "Full season",
                            "from": "2026-09-01",
                            "to": "2027-04-25",
                            "publication": "2027-05-02",
                        },
                    }
                }
            },
        }
        self.player = {
            "license": "122065",
            "name": "Alice Example",
            "ranking": "E4",
            "base_points": 100.0,
            "current_points": 110.0,
            "points_updated_on": "2026-10-01",
            "point_history": [
                {"date": "2026-09-01", "points": 100.0},
                {"date": "2026-10-01", "points": 110.0},
            ],
            "warnings": [],
            "match_days": [
                {
                    "date": "2026-09-05",
                    "location": "Club Hall",
                    "matches": [
                        {
                            "won": True,
                            "points_gained": 10.0,
                            "score": "3-1",
                            "opponent": "Bob Opponent",
                            "opponent_ranking": "E4",
                            "opponent_points": 150.0,
                        }
                    ],
                }
            ],
        }

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_month_bounds_are_clipped_to_season_periods(self):
        self.assertEqual(
            cli.month_bounds_for_season(self.config, "2026-2027", "2026-12"),
            ("2026-12-01", "2026-12-20"),
        )
        self.assertEqual(
            cli.month_bounds_for_season(self.config, "2026-2027", "2027-04"),
            ("2027-04-01", "2027-04-25"),
        )
        self.assertEqual(
            cli.find_season_for_month(self.config, "2027-04"),
            "2026-2027",
        )

    def test_monthly_snapshots_protect_data_and_calculate_month_delta(self):
        with patch.object(cli, "OUTPUT_DIRECTORY", self.output_directory):
            cli.generate_monthly_report(
                self.config,
                "2026-2027",
                "2026-09",
                [self.player],
                [],
                date(2026, 10, 2),
            )
            first_report = json.loads(
                (
                    self.output_directory
                    / "2026-2027"
                    / "monthly-2026-09.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(
                first_report["players"][0]["snapshot_points_delta"],
                10.0,
            )
            self.assertEqual(first_report["players"][0]["points_since_start"], 10.0)
            self.assertEqual(
                first_report["players"][0]["promotion_estimate"],
                "points_up",
            )

            next_player = dict(self.player)
            next_player["ranking"] = "E2"
            next_player["current_points"] = 125.0
            next_player["points_updated_on"] = "2026-11-01"
            next_player["point_history"] = [
                *self.player["point_history"],
                {"date": "2026-11-01", "points": 125.0},
            ]
            next_player["match_days"] = []
            cli.generate_monthly_report(
                self.config,
                "2026-2027",
                "2026-10",
                [next_player],
                [],
                date(2026, 11, 2),
            )

            report_path = (
                self.output_directory
                / "2026-2027"
                / "monthly-2026-10.json"
            )
            report = json.loads(report_path.read_text(encoding="utf-8"))
            player_report = report["players"][0]
            self.assertEqual(player_report["snapshot_points_delta"], 15.0)
            self.assertEqual(player_report["points_since_start"], 25.0)
            self.assertEqual(player_report["ranking_previous"], "E4")
            self.assertEqual(player_report["ranking_trend"], "up")
            self.assertEqual(player_report["matches"], 0)
            self.assertIsNone(player_report["win_ratio"])

            corrected_player = dict(self.player)
            corrected_player["current_points"] = 999.0
            cli.generate_monthly_report(
                self.config,
                "2026-2027",
                "2026-09",
                [corrected_player],
                [],
                date(2026, 10, 3),
            )

            snapshot_path = (
                self.output_directory
                / "2026-2027"
                / "snapshots"
                / "2026-09.json"
            )
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
            self.assertEqual(snapshot["players"][0]["current_points"], 110.0)
            self.assertEqual(
                snapshot["meta"]["points_updated_on"],
                "2026-10-01",
            )
            self.assertEqual(
                snapshot["meta"]["ranking_observed_on"],
                "2026-10-02",
            )
            self.assertEqual(snapshot["meta"]["captured_on"], "2026-10-02")

            with self.assertRaisesRegex(RuntimeError, "only be created or replaced"):
                cli.generate_monthly_report(
                    self.config,
                    "2026-2027",
                    "2026-09",
                    [corrected_player],
                    [],
                    date(2026, 10, 3),
                    force_snapshot=True,
                )
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
            self.assertEqual(snapshot["players"][0]["current_points"], 110.0)

    def test_historical_month_reconstruction_omits_unobserved_class(self):
        with patch.object(cli, "OUTPUT_DIRECTORY", self.output_directory):
            cli.generate_monthly_report(
                self.config,
                "2026-2027",
                "2026-09",
                [self.player],
                [],
                date(2026, 10, 3),
            )

        report_path = (
            self.output_directory
            / "2026-2027"
            / "monthly-2026-09.json"
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        player_report = report["players"][0]
        self.assertEqual(report["meta"]["snapshot_source"], "AFTT point history")
        self.assertIsNone(player_report["ranking"])
        self.assertEqual(player_report["current_points"], 110.0)
        self.assertEqual(player_report["snapshot_points_delta"], 10.0)
        self.assertFalse(
            (
                self.output_directory
                / "2026-2027"
                / "snapshots"
                / "2026-09.json"
            ).exists()
        )

    def test_period_report_excludes_matches_after_points_settled_through(self):
        player = {
            **self.player,
            "ranking": "D6",
            "points_updated_on": "2026-12-01",
            "match_days": [
                *self.player["match_days"],
                {
                    "date": "2026-12-13",
                    "location": "Tournoi W-Xhendelesse",
                    "matches": [
                        {
                            "won": False,
                            "points_gained": -31.8,
                            "score": "0-3",
                            "opponent": "Opponent",
                            "opponent_ranking": "D6",
                            "opponent_points": 750.0,
                        }
                    ],
                },
            ],
        }
        period = self.config["seasons"]["2026-2027"]["periods"]["first-half"]

        with patch.object(cli, "OUTPUT_DIRECTORY", self.output_directory):
            cli.generate_period_reports(
                self.config,
                [("2026-2027", "first-half", period)],
                [player],
                [],
                date(2026, 12, 16),
                cli.points_update_summary([player]),
            )

        report = json.loads(
            (
                self.output_directory
                / "2026-2027"
                / "first-half.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(report["meta"]["to"], "2026-11-30")
        self.assertEqual(report["meta"]["points_updated_on"], "2026-12-01")
        self.assertEqual(report["meta"]["ranking_observed_on"], "2026-12-16")
        self.assertEqual(report["players"][0]["ranking"], "D6")
        self.assertEqual(report["players"][0]["matches"], 1)
        self.assertEqual(report["players"][0]["losses"], 0)

    def test_monthly_snapshot_rejects_stale_aftt_profile_before_writing(self):
        stale_player = {
            **self.player,
            "points_updated_on": "2026-09-01",
        }

        with patch.object(cli, "OUTPUT_DIRECTORY", self.output_directory):
            with self.assertRaisesRegex(RuntimeError, "Profiles not updated"):
                cli.generate_monthly_report(
                    self.config,
                    "2026-2027",
                    "2026-09",
                    [stale_player],
                    [],
                    date(2026, 10, 2),
                )

        self.assertFalse(
            (
                self.output_directory
                / "2026-2027"
                / "snapshots"
                / "2026-09.json"
            ).exists()
        )


class FetchingTests(unittest.TestCase):
    def test_rate_limited_request_waits_for_retry_after_before_retrying(self):
        rate_limited = Mock()
        rate_limited.status_code = 429
        rate_limited.headers = {"Retry-After": "7"}
        success = Mock()
        success.text = "player page"
        session = Mock()
        session.get.side_effect = [
            requests.HTTPError(response=rate_limited),
            success,
        ]

        with (
            patch.object(fetching, "_get_session", return_value=session),
            patch.object(fetching.time, "sleep") as sleep,
        ):
            page = fetching.fetch_text("https://example.test/player", attempts=2)

        self.assertEqual(page, "player page")
        sleep.assert_called_once_with(7.0)
        self.assertEqual(session.get.call_count, 2)

    def test_fetching_serializes_player_page_requests(self):
        active = 0
        peak_active = 0
        lock = threading.Lock()

        def fake_fetch_text(_url):
            nonlocal active, peak_active
            with lock:
                active += 1
                peak_active = max(peak_active, active)
            time.sleep(0.03)
            with lock:
                active -= 1
            return ""

        with (
            patch.object(fetching, "fetch_text", side_effect=fake_fetch_text),
            patch.object(fetching, "parse_player_page", side_effect=lambda license_number, _page: {
                "license": license_number,
                "warnings": [],
            }),
            patch.object(fetching, "REQUEST_PAUSE_SECONDS", 0.01),
        ):
            results = fetching.fetch_player_pages([str(number) for number in range(8)])

        self.assertEqual(len(results), 8)
        self.assertLessEqual(peak_active, fetching.MAX_WORKERS)
        self.assertEqual(peak_active, 1)


class ReportIndexTests(unittest.TestCase):
    def test_update_index_hides_periods_that_have_not_started(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            season_directory = output_directory / "2026-2027"
            season_directory.mkdir()
            reports.write_json(
                season_directory / "first-half.json",
                {
                    "meta": {
                        "season": "2026-2027",
                        "period": "first-half",
                        "label": "First half",
                        "from": "2026-09-01",
                        "to": "2026-12-20",
                        "publication": "2026-12-22",
                        "generated": "2026-12-16",
                        "provisional": True,
                        "player_count": 1,
                    }
                },
            )
            reports.write_json(
                season_directory / "second-half.json",
                {
                    "meta": {
                        "season": "2026-2027",
                        "period": "second-half",
                        "label": "Second half",
                        "from": "2027-01-01",
                        "to": "2027-04-25",
                        "publication": "2027-04-27",
                        "generated": "2026-12-15",
                        "provisional": True,
                        "player_count": 4,
                    }
                },
            )

            with patch.object(reports, "OUTPUT_DIRECTORY", output_directory):
                reports.update_index(today=date(2026, 12, 16))

            index = json.loads(
                (output_directory / "index.json").read_text(encoding="utf-8")
            )
            self.assertIn("first-half", index["seasons"]["2026-2027"])
            self.assertNotIn("second-half", index["seasons"]["2026-2027"])


if __name__ == "__main__":
    unittest.main()
