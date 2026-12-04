import json
import os
from pathlib import Path
from urllib.parse import urlparse

import requests


def validate_project_url(project_url):
    parsed_url = urlparse(project_url)
    if parsed_url.scheme == "https" and parsed_url.hostname:
        return
    if (
        parsed_url.scheme == "http"
        and parsed_url.hostname in {"localhost", "127.0.0.1", "::1"}
    ):
        return
    raise ValueError("SUPABASE_URL must use HTTPS (except for local development)")


def load_reports(directory):
    report_paths = sorted(Path(directory).glob("*/*.json"))
    reports = []
    for path in report_paths:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(f"Could not read report {path}: {error}") from error

        if not isinstance(report, dict) or not {
            "meta",
            "awards",
            "players",
        }.issubset(report):
            raise ValueError(f"Report {path} is missing required fields")
        if not isinstance(report["meta"], dict) or not {
            "season",
            "period",
        }.issubset(report["meta"]):
            raise ValueError(f"Report {path} has incomplete metadata")
        if not isinstance(report["players"], list):
            raise ValueError(f"Report {path} has an invalid players list")
        reports.append(report)

    return reports


def restore_reports(directory, project_url, service_role_key, http=requests):
    validate_project_url(project_url)
    base_url = f"{project_url.rstrip('/')}/rest/v1"
    headers = {
        "apikey": service_role_key,
        "Authorization": f"Bearer {service_role_key}",
    }
    response = http.get(
        f"{base_url}/season_reports",
        headers=headers,
        params={"select": "season,period,meta,awards"},
        timeout=30,
    )
    response.raise_for_status()
    reports = response.json()

    output_directory = Path(directory)
    for report in reports:
        season = report["season"]
        period = report["period"]
        if (
            not season
            or not period
            or season in {".", ".."}
            or period in {".", ".."}
            or Path(season).name != season
            or Path(period).name != period
            or "\\" in season
            or "\\" in period
        ):
            raise ValueError("Database contains an invalid season or period name")

        player_response = http.get(
            f"{base_url}/player_statistics",
            headers=headers,
            params={
                "select": "statistics",
                "season": f"eq.{season}",
                "period": f"eq.{period}",
            },
            timeout=30,
        )
        player_response.raise_for_status()
        report["players"] = [
            row["statistics"] for row in player_response.json()
        ]

        report_path = output_directory / season / f"{period}.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return len(reports)


def sync_report(report, project_url, service_role_key, http=requests):
    validate_project_url(project_url)
    response = http.post(
        f"{project_url.rstrip('/')}/rest/v1/rpc/sync_season_report",
        headers={
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
        },
        json={"report": report},
        timeout=30,
    )
    response.raise_for_status()


def main():
    project_url = os.environ.get("SUPABASE_URL")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not project_url or not service_role_key:
        raise SystemExit(
            "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY before importing."
        )

    from .constants import OUTPUT_DIRECTORY

    reports = load_reports(OUTPUT_DIRECTORY)
    if not reports:
        print("No reports to import: no configured season period has started.")
        return
    for report in reports:
        sync_report(report, project_url, service_role_key)
        meta = report["meta"]
        print(f"Imported {meta['season']} / {meta['period']}")


def restore_main():
    project_url = os.environ.get("SUPABASE_URL")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not project_url or not service_role_key:
        raise SystemExit(
            "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY before restoring reports."
        )

    from .constants import OUTPUT_DIRECTORY

    count = restore_reports(
        OUTPUT_DIRECTORY,
        project_url,
        service_role_key,
    )
    print(f"Restored {count} reports into the temporary report cache.")


if __name__ == "__main__":
    main()
