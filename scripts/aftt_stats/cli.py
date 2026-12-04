import argparse
import json
import sys
from datetime import date

from .constants import CONFIG_PATH, OUTPUT_DIRECTORY
from .fetching import fetch_license_numbers, fetch_player_pages, fetch_text
from .parsing import parse_player_page
from .reports import load_json, update_index, write_json
from .statistics import calculate_awards, calculate_period_statistics
from .constants import BASE_URL


def build_argument_parser():
    parser = argparse.ArgumentParser(
        description=(
            "AFTT club statistics reports.\n\n"
            "The club page provides player licenses. Each player page provides "
            "match history, dates, and ranking-point changes. A period contains "
            "matches whose dates fall inside the period configured in config.json."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="also regenerate finalized reports",
    )
    parser.add_argument(
        "--season",
        help="process only this season, for example 2026-2027",
    )
    parser.add_argument(
        "--debug",
        metavar="LICENSE",
        help="display analysis for one player page and exit",
    )
    return parser


def main():
    arguments = build_argument_parser().parse_args()
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    club = config["club"]

    if arguments.debug:
        page = fetch_text(
            f"{BASE_URL}/tools/fiche.php?licenceID={arguments.debug}"
        )
        print(
            json.dumps(
                parse_player_page(arguments.debug, page),
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    today = date.today()
    reports_to_generate = []
    for season, season_config in config["seasons"].items():
        if arguments.season and season != arguments.season:
            continue

        for period_id, period in season_config["periods"].items():
            if date.fromisoformat(period["from"]) > today:
                continue

            existing_report = load_json(
                OUTPUT_DIRECTORY / season / f"{period_id}.json"
            )
            if (
                existing_report
                and not existing_report["meta"]["provisional"]
                and not arguments.force
            ):
                continue

            reports_to_generate.append((season, period_id, period))

    if not reports_to_generate:
        print("Nothing to generate: every available report is finalized.")
        update_index()
        return

    licenses = fetch_license_numbers(club)
    if not licenses:
        sys.exit(
            "No licenses found on the club page. The AFTT page layout may have changed."
        )
    print(f"Found {len(licenses)} licenses for {club}")

    player_pages = []
    failed_licenses = []
    for license_number, (player, error) in zip(
        licenses,
        fetch_player_pages(licenses),
    ):
        if error is not None:
            failed_licenses.append(license_number)
            print(f"  ERROR {license_number}: {error}")
            continue

        for warning in player["warnings"]:
            print(f"  WARNING {player['name']} ({license_number}): {warning}")
        player_pages.append(player)

    if len(failed_licenses) > len(licenses) * 0.1:
        sys.exit(
            "More than 10% of player pages failed. "
            "No report was written to avoid publishing false data."
        )

    for season, period_id, period in reports_to_generate:
        players = [
            statistics
            for player in player_pages
            if (
                statistics := calculate_period_statistics(
                    player,
                    period["from"],
                    period["to"],
                )
            )
        ]
        provisional = today < date.fromisoformat(period["publication"])
        report = {
            "meta": {
                "club": club,
                "club_name": config.get("club_name", club),
                "season": season,
                "period": period_id,
                "label": period["label"],
                "from": period["from"],
                "to": period["to"],
                "publication": period["publication"],
                "provisional": provisional,
                "generated": today.isoformat(),
                "player_count": len(players),
                "player_count_without_matches": len(player_pages) - len(players),
                "failed_licenses": failed_licenses,
                "warning_count": sum(
                    len(player["warnings"]) for player in player_pages
                ),
            },
            "awards": (
                calculate_awards(players, config.get("minimum_ratio_matches", 8))
                if players
                else {}
            ),
            "roster": [
                {
                    "license": player["license"],
                    "name": player["name"],
                    "ranking": player["ranking"],
                }
                for player in player_pages
            ],
            "players": sorted(players, key=lambda player: -player["win_ratio"]),
        }
        write_json(OUTPUT_DIRECTORY / season / f"{period_id}.json", report)
        status = "PROVISIONAL" if provisional else "FINALIZED"
        print(
            f"{season} / {period_id}: {len(players)} players - {status}"
        )

    update_index()
