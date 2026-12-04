import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from scripts.aftt_stats.supabase_sync import (
    load_reports,
    restore_reports,
    sync_report,
    validate_project_url,
)


class SupabaseReportImportTests(unittest.TestCase):
    def test_project_url_requires_https_outside_local_development(self):
        with self.assertRaisesRegex(ValueError, "must use HTTPS"):
            validate_project_url("http://club-project.supabase.co")

        validate_project_url("http://localhost:54321")

    def test_load_reports_reads_only_season_report_files(self):
        report = {
            "meta": {"season": "2026-2027", "period": "midseason"},
            "awards": {},
            "players": [],
        }

        with tempfile.TemporaryDirectory() as temporary_directory:
            report_path = Path(temporary_directory) / "2026-2027" / "midseason.json"
            report_path.parent.mkdir()
            report_path.write_text(json.dumps(report), encoding="utf-8")
            (Path(temporary_directory) / "index.json").write_text(
                json.dumps({"seasons": {}}),
                encoding="utf-8",
            )

            self.assertEqual(load_reports(temporary_directory), [report])

    def test_load_reports_returns_no_reports_for_empty_directory(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            self.assertEqual(load_reports(temporary_directory), [])

    def test_restore_reports_recreates_json_cache_from_private_database(self):
        http = Mock()
        http.get.side_effect = [
            Mock(
                json=Mock(return_value=[{
                    "season": "2026-2027",
                    "period": "midseason",
                    "meta": {"season": "2026-2027", "period": "midseason"},
                    "awards": {},
                }]),
            ),
            Mock(json=Mock(return_value=[{"statistics": {"license": "123"}}])),
        ]

        with tempfile.TemporaryDirectory() as temporary_directory:
            count = restore_reports(
                temporary_directory,
                "https://club-project.supabase.co",
                "service-secret",
                http,
            )
            restored = json.loads(
                (
                    Path(temporary_directory)
                    / "2026-2027"
                    / "midseason.json"
                ).read_text(encoding="utf-8")
            )

        self.assertEqual(count, 1)
        self.assertEqual(restored["players"], [{"license": "123"}])
        self.assertEqual(http.get.call_count, 2)

    def test_sync_report_calls_the_database_rpc_with_service_credentials(self):
        report = {"meta": {"season": "2026-2027", "period": "midseason"}}
        http = Mock()
        http.post.return_value.raise_for_status.return_value = None

        sync_report(
            report,
            "https://club-project.supabase.co/",
            "service-secret",
            http,
        )

        http.post.assert_called_once_with(
            "https://club-project.supabase.co/rest/v1/rpc/sync_season_report",
            headers={
                "apikey": "service-secret",
                "Authorization": "Bearer service-secret",
                "Content-Type": "application/json",
            },
            json={"report": report},
            timeout=30,
        )

    def test_sync_report_surfaces_http_failures(self):
        http = Mock()
        http.post.return_value.raise_for_status.side_effect = RuntimeError("HTTP 500")

        with self.assertRaisesRegex(RuntimeError, "HTTP 500"):
            sync_report(
                {},
                "https://club-project.supabase.co",
                "service-secret",
                http,
            )


if __name__ == "__main__":
    unittest.main()
