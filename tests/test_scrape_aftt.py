import threading
import time
import unittest
from unittest.mock import Mock, patch

import requests
from scripts.aftt_stats import fetching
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


class PeriodStatisticsTests(unittest.TestCase):
    def test_period_summary_preserves_expected_values(self):
        player = {
            "license": "122065",
            "name": "Alice Example",
            "ranking": "B2",
            "base_points": 1190.0,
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
        self.assertEqual(summary["winning_streak"], 1)
        self.assertIsNone(calculate_period_statistics(player, "2027-01-01", "2027-02-01"))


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


if __name__ == "__main__":
    unittest.main()
