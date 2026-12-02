#!/usr/bin/env python3
"""
AFTT club statistics reports.

The club page provides player licenses. Each player page provides match history,
dates, and ranking-point changes. A period contains matches whose dates fall
inside the period configured in config.json.

Usage:
  python scripts/scrape_aftt.py                    # automatic workflow mode
  python scripts/scrape_aftt.py --force            # regenerate finalized reports
  python scripts/scrape_aftt.py --debug 122065     # inspect one player page
"""

import argparse
import json
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "config.json"
OUTPUT_DIRECTORY = ROOT / "site" / "data"
BASE_URL = "https://data.aftt.be"
HEADERS = {"User-Agent": "StatsClubAFTT/2.0 (internal club statistics)"}
REQUEST_PAUSE_SECONDS = 0.5


def fetch_text(url, attempts=3):
    for attempt in range(attempts):
        try:
            response = requests.get(url, headers=HEADERS, timeout=30)
            response.raise_for_status()
            response.encoding = "utf-8"
            return response.text
        except requests.RequestException:
            if attempt == attempts - 1:
                raise
            time.sleep(2 * (attempt + 1))


def fetch_license_numbers(club):
    page = fetch_text(f"{BASE_URL}/ranking/clubs.php?indice={club}")
    return sorted(set(re.findall(r"licenceID=(\d+)", page)))


def parse_number(value):
    """Convert '2 278,54', '+32,00', or '1961.56' to a float."""
    normalized = (
        value.replace("\u202f", "")
        .replace("\u00a0", "")
        .replace(" ", "")
        .replace(",", ".")
    )
    return float(normalized)


def parse_player_name_and_ranking(lines, license_number):
    name = license_number
    ranking = "?"

    for line in lines:
        if line.startswith(f"{license_number} - "):
            parts = line.split(" - ")
            if len(parts) >= 3:
                name = " - ".join(parts[1:-1]).title()
                ranking = parts[-1]
                break

    return name, ranking


def find_point_value(pattern, text):
    match = re.search(pattern + r"(\d[\d\s\u202f\u00a0]*,\d{2})", text)
    return parse_number(match.group(1)) if match else None


def parse_match_days(lines):
    match_days = []
    current_day = None

    for line_index, line in enumerate(lines):
        date_match = re.match(r"^(\d{2})/(\d{2})/(\d{4}) - (.+)$", line)
        if date_match:
            current_day = {
                "date": f"{date_match.group(3)}-{date_match.group(2)}-{date_match.group(1)}",
                "location": date_match.group(4),
                "total": None,
                "matches": [],
            }
            match_days.append(current_day)
            continue

        if current_day is None:
            continue

        total_match = re.match(
            r"^Total\s*:\s*([+-]?\d+(?:[.,]\d+)?)\s*pts",
            line,
        )
        if total_match:
            current_day["total"] = parse_number(total_match.group(1))
            continue

        if re.fullmatch(r"\d-\d", line) and 2 <= line_index and line_index + 2 < len(lines):
            opponent_points = re.fullmatch(r"(\d+(?:\.\d+)?) pts", lines[line_index + 1])
            points_gained = re.fullmatch(r"([+-]\d+(?:\.\d+)?) pts", lines[line_index + 2])
            if opponent_points and points_gained:
                first_score, second_score = map(int, line.split("-"))
                current_day["matches"].append(
                    {
                        "opponent": lines[line_index - 2].title(),
                        "opponent_ranking": lines[line_index - 1],
                        "score": line,
                        "won": first_score > second_score,
                        "opponent_points": float(opponent_points.group(1)),
                        "points_gained": float(points_gained.group(1)),
                    }
                )

    return match_days


def validate_integrity(match_days, current_points, base_points):
    warnings = []

    for match_day in match_days:
        match_total = sum(match["points_gained"] for match in match_day["matches"])
        if match_day["total"] is not None and abs(match_total - match_day["total"]) > 0.5:
            warnings.append(
                f"{match_day['date']}: matches={match_total:+.0f} != total={match_day['total']:+.0f}"
            )

    if current_points is not None and base_points is not None:
        all_match_points = sum(
            match["points_gained"]
            for match_day in match_days
            for match in match_day["matches"]
        )
        if abs(all_match_points - (current_points - base_points)) > 1.5:
            warnings.append(
                f"sum of points {all_match_points:+.0f} != "
                f"current points - base points {current_points - base_points:+.1f}"
            )

    return warnings


def parse_player_page(license_number, page):
    soup = BeautifulSoup(page, "html.parser")
    for unwanted_element in soup(["script", "style"]):
        unwanted_element.decompose()

    lines = [
        re.sub(r"\s+", " ", line).strip()
        for line in soup.get_text("\n").split("\n")
    ]
    lines = [line for line in lines if line]
    flat_text = " ".join(lines)

    name, ranking = parse_player_name_and_ranking(lines, license_number)
    current_points = find_point_value(r"Points actuels\s*", flat_text)
    base_points = find_point_value(r"Points de base\s*", flat_text)
    match_days = parse_match_days(lines)
    warnings = validate_integrity(match_days, current_points, base_points)

    return {
        "license": license_number,
        "name": name,
        "ranking": ranking,
        "current_points": current_points,
        "base_points": base_points,
        "match_days": match_days,
        "warnings": warnings,
    }


def calculate_period_statistics(player, start_date, end_date):
    period_matches = [
        (match_day, match)
        for match_day in player["match_days"]
        if start_date <= match_day["date"] <= end_date
        for match in match_day["matches"]
    ]
    if not period_matches:
        return None

    wins = sum(1 for _, match in period_matches if match["won"])
    losses = len(period_matches) - wins
    points_taken = sum(match["points_gained"] for _, match in period_matches)

    starting_points = None
    if player["base_points"] is not None:
        earlier_points = sum(
            match["points_gained"]
            for match_day in player["match_days"]
            if match_day["date"] < start_date
            for match in match_day["matches"]
        )
        starting_points = player["base_points"] + earlier_points

    wins_in_period = [
        (match_day, match)
        for match_day, match in period_matches
        if match["won"]
    ]
    best_performance = None
    best_opponent_beaten = None

    if wins_in_period:
        match_day, match = max(
            wins_in_period,
            key=lambda item: (item[1]["points_gained"], item[1]["opponent_points"]),
        )
        best_performance = {
            "points_gained": match["points_gained"],
            "score": match["score"],
            "opponent": match["opponent"],
            "opponent_ranking": match["opponent_ranking"],
            "opponent_points": match["opponent_points"],
            "date": match_day["date"],
        }

        match_day, match = max(
            wins_in_period,
            key=lambda item: item[1]["opponent_points"],
        )
        best_opponent_beaten = {
            "opponent_points": match["opponent_points"],
            "score": match["score"],
            "opponent": match["opponent"],
            "opponent_ranking": match["opponent_ranking"],
            "points_gained": match["points_gained"],
            "date": match_day["date"],
        }

    points_by_match_day = {}
    for match_day, match in period_matches:
        key = (match_day["date"], match_day["location"])
        points_by_match_day[key] = points_by_match_day.get(key, 0) + match["points_gained"]
    (best_day, best_location), best_day_gain = max(
        points_by_match_day.items(),
        key=lambda item: item[1],
    )

    current_streak = longest_streak = 0
    for _, match in sorted(
        period_matches,
        key=lambda item: item[0]["date"],
    ):
        current_streak = current_streak + 1 if match["won"] else 0
        longest_streak = max(longest_streak, current_streak)

    return {
        "license": player["license"],
        "name": player["name"],
        "ranking": player["ranking"],
        "matches": wins + losses,
        "wins": wins,
        "losses": losses,
        "win_ratio": round(wins / (wins + losses), 3),
        "starting_points": round(starting_points, 1) if starting_points is not None else None,
        "points_taken": round(points_taken, 1),
        "progression_percent": round(points_taken / starting_points * 100, 1) if starting_points else None,
        "best_performance": best_performance,
        "best_opponent_beaten": best_opponent_beaten,
        "best_match_day": {
            "points_gained": round(best_day_gain, 1),
            "date": best_day,
            "location": best_location,
        },
        "winning_streak": longest_streak,
    }


def format_iso_date(iso_date):
    return f"{iso_date[8:10]}/{iso_date[5:7]}/{iso_date[:4]}"


def format_signed_number(value, decimal_places=1):
    return f"{value:+.{decimal_places}f}".replace(".", ",")


def build_ranking(
    players,
    sort_key,
    display_value,
    display_text,
    detail_text,
    filter_players=lambda player: True,
    limit=5,
):
    ranked_players = [
        player
        for player in players
        if filter_players(player) and sort_key(player) is not None
    ]
    ranked_players.sort(key=sort_key, reverse=True)
    return [
        {
            "license": player["license"],
            "name": player["name"],
            "value": display_value(player),
            "display": display_text(player),
            "detail": detail_text(player),
        }
        for player in ranked_players[:limit]
    ]


def calculate_awards(players, minimum_matches):
    return {
        "win_ratio": {
            "title": "Best win/loss ratio",
            "rule": f"Minimum {minimum_matches} matches played.",
            "top": build_ranking(
                players,
                lambda player: (player["win_ratio"], player["wins"]),
                lambda player: player["win_ratio"] * 100,
                lambda player: f"{player['win_ratio'] * 100:.0f}%",
                lambda player: f"{player['wins']} W - {player['losses']} L",
                filter_players=lambda player: player["matches"] >= minimum_matches,
            ),
        },
        "points_taken": {
            "title": "Most points gained",
            "rule": "Sum of point gains and losses during the period.",
            "top": build_ranking(
                players,
                lambda player: player["points_taken"],
                lambda player: player["points_taken"],
                lambda player: format_signed_number(player["points_taken"]) + " pts",
                lambda player: (
                    f"{player['starting_points']:.0f} -> "
                    f"{player['starting_points'] + player['points_taken']:.0f}"
                    if player["starting_points"] is not None
                    else ""
                ),
            ),
        },
        "progression": {
            "title": "Best progression",
            "rule": "Points gained relative to starting points, minimum 5 matches.",
            "top": build_ranking(
                players,
                lambda player: player["progression_percent"],
                lambda player: player["progression_percent"],
                lambda player: format_signed_number(player["progression_percent"]) + " %",
                lambda player: (
                    f"{format_signed_number(player['points_taken'], 0)} pts "
                    f"- start {player['starting_points']:.0f}"
                ),
                filter_players=lambda player: player["matches"] >= 5,
            ),
        },
        "performance": {
            "title": "Best performance",
            "rule": "Win that earned the most points in a single match.",
            "top": build_ranking(
                players,
                lambda player: (
                    (player["best_performance"]["points_gained"], player["best_performance"]["opponent_points"])
                    if player["best_performance"]
                    else None
                ),
                lambda player: player["best_performance"]["points_gained"],
                lambda player: format_signed_number(player["best_performance"]["points_gained"], 0) + " pts",
                lambda player: (
                    f"{player['best_performance']['score']} against "
                    f"{player['best_performance']['opponent']} "
                    f"({player['best_performance']['opponent_ranking']}, "
                    f"{player['best_performance']['opponent_points']:.0f} pts)"
                ),
            ),
        },
        "opponent": {
            "title": "Highest-ranked opponent beaten",
            "rule": "Highest point total among beaten opponents.",
            "top": build_ranking(
                players,
                lambda player: (
                    player["best_opponent_beaten"]["opponent_points"]
                    if player["best_opponent_beaten"]
                    else None
                ),
                lambda player: player["best_opponent_beaten"]["opponent_points"],
                lambda player: f"{player['best_opponent_beaten']['opponent_points']:.0f} pts",
                lambda player: (
                    f"{player['best_opponent_beaten']['opponent']} "
                    f"({player['best_opponent_beaten']['opponent_ranking']}), "
                    f"{player['best_opponent_beaten']['score']}"
                ),
            ),
        },
        "match_day": {
            "title": "Best match day",
            "rule": "Largest point gain during a single match day.",
            "top": build_ranking(
                players,
                lambda player: player["best_match_day"]["points_gained"],
                lambda player: player["best_match_day"]["points_gained"],
                lambda player: format_signed_number(player["best_match_day"]["points_gained"], 0) + " pts",
                lambda player: (
                    f"{format_iso_date(player['best_match_day']['date'])} "
                    f"- {player['best_match_day']['location']}"
                ),
            ),
        },
        "winning_streak": {
            "title": "Longest winning streak",
            "rule": "Consecutive wins; match order within the same day is approximate.",
            "top": build_ranking(
                players,
                lambda player: player["winning_streak"],
                lambda player: player["winning_streak"],
                lambda player: f"{player['winning_streak']} wins",
                lambda player: f"{player['wins']} W - {player['losses']} L",
            ),
        },
    }


def load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def update_index():
    index = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seasons": {},
    }

    for report_path in sorted(OUTPUT_DIRECTORY.glob("*/*.json")):
        report = load_json(report_path)
        if not report or "meta" not in report:
            continue
        meta = report["meta"]
        index["seasons"].setdefault(meta["season"], {})[meta["period"]] = {
            "label": meta["label"],
            "file": f"data/{report_path.parent.name}/{report_path.name}",
            "provisional": meta["provisional"],
            "from": meta["from"],
            "to": meta["to"],
            "publication": meta["publication"],
            "generated": meta["generated"],
            "player_count": meta["player_count"],
        }

    write_json(OUTPUT_DIRECTORY / "index.json", index)


def build_argument_parser():
    parser = argparse.ArgumentParser(
        description=__doc__,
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
    for license_number in licenses:
        try:
            page = fetch_text(
                f"{BASE_URL}/tools/fiche.php?licenceID={license_number}"
            )
            player = parse_player_page(license_number, page)
            for warning in player["warnings"]:
                print(f"  WARNING {player['name']} ({license_number}): {warning}")
            player_pages.append(player)
        except Exception as error:
            failed_licenses.append(license_number)
            print(f"  ERROR {license_number}: {error}")
        time.sleep(REQUEST_PAUSE_SECONDS)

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
            "players": sorted(players, key=lambda player: -player["win_ratio"]),
        }
        write_json(OUTPUT_DIRECTORY / season / f"{period_id}.json", report)
        status = "PROVISIONAL" if provisional else "FINALIZED"
        print(
            f"{season} / {period_id}: {len(players)} players - {status}"
        )

    update_index()


if __name__ == "__main__":
    main()
