import argparse
import calendar
import json
import sys
from datetime import date

from .constants import CONFIG_PATH, OUTPUT_DIRECTORY
from .fetching import fetch_license_numbers, fetch_player_pages, fetch_text
from .parsing import parse_player_page
from .reports import load_json, load_snapshot, save_snapshot, update_index, write_json
from .statistics import calculate_awards, calculate_period_statistics
from .constants import BASE_URL


RANKING_ORDER = (
    "NC", "E6", "E4", "E2", "E0", "D6", "D4", "D2", "D0",
    "C6", "C4", "C2", "C0", "B6", "B4", "B2", "B0", "A3", "A2", "A1",
)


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
    parser.add_argument(
        "--monthly",
        action="store_true",
        help="generate the previous month's report and protected ranking snapshot",
    )
    parser.add_argument(
        "--month",
        help="month to report in YYYY-MM format; defaults to the previous month",
    )
    parser.add_argument(
        "--force-snapshot",
        action="store_true",
        help="replace an existing monthly snapshot explicitly",
    )
    return parser


def month_bounds(month):
    try:
        first_day = date.fromisoformat(f"{month}-01")
    except ValueError as error:
        raise ValueError(f"Invalid month {month!r}; expected YYYY-MM.") from error

    if first_day.strftime("%Y-%m") != month:
        raise ValueError(f"Invalid month {month!r}; expected YYYY-MM.")
    last_day = date(
        first_day.year,
        first_day.month,
        calendar.monthrange(first_day.year, first_day.month)[1],
    )
    return first_day.isoformat(), last_day.isoformat()


def month_bounds_for_season(config, season, month):
    month_start, month_end = month_bounds(month)
    periods = config["seasons"][season]["periods"]
    active_periods = [
        period for period_id, period in periods.items() if period_id != "total"
    ] or list(periods.values())
    overlapping_periods = [
        period
        for period in active_periods
        if period["from"] <= month_end and month_start <= period["to"]
    ]
    if not overlapping_periods:
        raise ValueError(f"Month {month} is outside season {season}.")

    start_date = max(month_start, min(period["from"] for period in overlapping_periods))
    end_date = min(month_end, max(period["to"] for period in overlapping_periods))
    return start_date, end_date


def previous_month(month):
    year, month_number = map(int, month.split("-"))
    if month_number == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month_number - 1:02d}"


def find_season_for_month(config, month, requested_season=None):
    month_start, month_end = month_bounds(month)
    matching_seasons = []
    for season, season_config in config["seasons"].items():
        if requested_season and season != requested_season:
            continue
        periods = season_config["periods"]
        active_periods = [
            period for period_id, period in periods.items() if period_id != "total"
        ] or list(periods.values())
        overlaps_period = any(
            period["from"] <= month_end and month_start <= period["to"]
            for period in active_periods
        )
        if overlaps_period:
            matching_seasons.append(season)

    if len(matching_seasons) != 1:
        if requested_season:
            raise ValueError(f"Month {month} is outside season {requested_season}.")
        raise ValueError(f"Could not identify one season for month {month}.")
    return matching_seasons[0]


def rank_trend(previous_ranking, current_ranking):
    if not previous_ranking or not current_ranking:
        return None

    previous = previous_ranking.strip().upper()
    current = current_ranking.strip().upper()
    if previous == "NCNC":
        previous = "NC"
    if current == "NCNC":
        current = "NC"
    try:
        previous_index = RANKING_ORDER.index(previous)
        current_index = RANKING_ORDER.index(current)
    except ValueError:
        return "unknown"

    if current_index > previous_index:
        return "up"
    if current_index < previous_index:
        return "down"
    return "unchanged"


def estimate_promotion(trend, points_delta):
    if trend is None:
        return "points_up" if points_delta is not None and points_delta > 0 else "baseline"
    if trend == "up":
        return "class_up"
    if trend == "down":
        return "class_down"
    if trend == "unknown":
        return "unknown"
    if points_delta is not None and points_delta > 0:
        return "points_up"
    return "unchanged"


def generate_monthly_report(
    config,
    season,
    month,
    player_pages,
    failed_licenses,
    today,
    force_snapshot=False,
):
    if failed_licenses:
        raise RuntimeError(
            "Monthly snapshots require every player page; no report or snapshot was written. "
            f"Failed licenses: {', '.join(failed_licenses)}"
        )

    start_date, end_date = month_bounds_for_season(config, season, month)
    snapshot_path = OUTPUT_DIRECTORY / season / "snapshots" / f"{month}.json"
    new_snapshot = {
        "meta": {
            "season": season,
            "month": month,
            "from": start_date,
            "to": end_date,
            "captured_on": today.isoformat(),
            "updated_after": f"{month}-01",
            "player_count": len(player_pages),
        },
        "players": [
            {
                "license": player["license"],
                "name": player["name"],
                "ranking": player["ranking"],
                "base_points": player["base_points"],
                "current_points": player["current_points"],
            }
            for player in player_pages
        ],
    }
    snapshot, snapshot_created = save_snapshot(
        snapshot_path,
        new_snapshot,
        force=force_snapshot,
    )
    snapshot_players = {
        player["license"]: player for player in snapshot["players"]
    }

    prior_month = previous_month(month)
    prior_path = OUTPUT_DIRECTORY / season / "snapshots" / f"{prior_month}.json"
    prior_snapshot = load_snapshot(prior_path)
    prior_players = {
        player["license"]: player for player in prior_snapshot["players"]
    } if prior_snapshot else {}

    report_players = []
    for player in player_pages:
        snapshot_player = snapshot_players[player["license"]]
        prior_player = prior_players.get(player["license"])
        statistics = calculate_period_statistics(
            player,
            start_date,
            end_date,
        )
        if statistics is None:
            statistics = {
                "license": player["license"],
                "name": player["name"],
                "ranking": snapshot_player["ranking"],
                "base_points": snapshot_player["base_points"],
                "current_points": snapshot_player["current_points"],
                "matches": 0,
                "wins": 0,
                "losses": 0,
                "win_ratio": None,
                "starting_points": snapshot_player["base_points"],
                "points_taken": 0.0,
                "progression_percent": None,
                "best_performance": None,
                "best_opponent_beaten": None,
                "best_match_day": None,
                "winning_streak": 0,
            }
        else:
            statistics["ranking"] = snapshot_player["ranking"]
            statistics["base_points"] = snapshot_player["base_points"]
            statistics["current_points"] = snapshot_player["current_points"]

        current_points = snapshot_player["current_points"]
        statistics["snapshot_points_delta"] = (
            round(current_points - prior_player["current_points"], 1)
            if prior_player
            and current_points is not None
            and prior_player["current_points"] is not None
            else None
        )
        statistics["points_since_start"] = (
            round(current_points - snapshot_player["base_points"], 1)
            if current_points is not None
            and snapshot_player["base_points"] is not None
            else None
        )
        statistics["ranking_previous"] = (
            prior_player["ranking"] if prior_player else None
        )
        statistics["ranking_trend"] = rank_trend(
            statistics["ranking_previous"],
            snapshot_player["ranking"],
        )
        statistics["promotion_estimate"] = estimate_promotion(
            statistics["ranking_trend"],
            (
                statistics["snapshot_points_delta"]
                if prior_player
                else statistics["points_since_start"]
            ),
        )
        report_players.append(statistics)

    period_id = f"monthly-{month}"
    report = {
        "meta": {
            "club": config["club"],
            "club_name": config.get("club_name", config["club"]),
            "season": season,
            "period": period_id,
            "label": f"{month}",
            "from": start_date,
            "to": end_date,
            "publication": today.isoformat(),
            "provisional": False,
            "generated": today.isoformat(),
            "snapshot_date": snapshot["meta"]["captured_on"],
            "comparison_month": prior_month if prior_snapshot else None,
            "player_count": sum(player["matches"] > 0 for player in report_players),
            "player_count_without_matches": sum(
                player["matches"] == 0 for player in report_players
            ),
            "failed_licenses": [],
            "warning_count": sum(
                len(player["warnings"]) for player in player_pages
            ),
        },
        "awards": (
            calculate_awards(
                [player for player in report_players if player["matches"]],
                config.get("minimum_ratio_matches", 8),
            )
            if any(player["matches"] for player in report_players)
            else {}
        ),
        "players": sorted(
            report_players,
            key=lambda player: (
                player["win_ratio"] is not None,
                player["win_ratio"] or 0,
            ),
            reverse=True,
        ),
    }
    write_json(OUTPUT_DIRECTORY / season / f"{period_id}.json", report)
    status = "created" if snapshot_created else "preserved"
    print(
        f"{season} / {period_id}: {len(report_players)} players; "
        f"snapshot {status} ({snapshot['meta']['captured_on']})"
    )


def main():
    arguments = build_argument_parser().parse_args()
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    club = config["club"]

    if arguments.force_snapshot and not arguments.monthly:
        sys.exit("--force-snapshot can only be used with --monthly.")
    if arguments.month and not arguments.monthly:
        sys.exit("--month can only be used with --monthly.")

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
    monthly_month = None
    monthly_season = None
    if arguments.monthly:
        monthly_month = arguments.month or previous_month(today.strftime("%Y-%m"))
        try:
            month_bounds(monthly_month)
            monthly_season = find_season_for_month(
                config,
                monthly_month,
                arguments.season,
            )
            latest_month = previous_month(today.strftime("%Y-%m"))
            if monthly_month != latest_month:
                archived_snapshot = load_snapshot(
                    OUTPUT_DIRECTORY
                    / monthly_season
                    / "snapshots"
                    / f"{monthly_month}.json"
                )
                if (
                    archived_snapshot is None
                    or arguments.force_snapshot
                    or monthly_month > latest_month
                ):
                    raise ValueError(
                        "A new snapshot can only be captured for the previous "
                        "calendar month. Older months require an existing archive."
                    )
        except ValueError as error:
            sys.exit(str(error))

    reports_to_generate = []
    if not arguments.monthly:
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

    if not reports_to_generate and not arguments.monthly:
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

    if arguments.monthly:
        try:
            generate_monthly_report(
                config,
                monthly_season,
                monthly_month,
                player_pages,
                failed_licenses,
                today,
                force_snapshot=arguments.force_snapshot,
            )
        except (RuntimeError, ValueError) as error:
            sys.exit(str(error))
        update_index()
        return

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
            "players": sorted(players, key=lambda player: -player["win_ratio"]),
        }
        write_json(OUTPUT_DIRECTORY / season / f"{period_id}.json", report)
        status = "PROVISIONAL" if provisional else "FINALIZED"
        print(
            f"{season} / {period_id}: {len(players)} players - {status}"
        )

    update_index()
