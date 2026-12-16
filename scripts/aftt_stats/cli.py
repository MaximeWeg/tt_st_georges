import argparse
import calendar
import json
import sys
from datetime import date, timedelta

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


def next_month(month):
    year, month_number = map(int, month.split("-"))
    if month_number == 12:
        return f"{year + 1:04d}-01"
    return f"{year:04d}-{month_number + 1:02d}"


def points_at_date(player, target_date):
    history = player.get("point_history", [])
    exact_points = [
        entry["points"] for entry in history if entry["date"] == target_date
    ]
    if exact_points:
        return exact_points[-1]

    if player.get("points_updated_on") == target_date:
        return player.get("current_points")

    earlier_entries = [
        entry for entry in history if entry["date"] < target_date
    ]
    if not earlier_entries:
        return None

    latest_entry = max(earlier_entries, key=lambda entry: entry["date"])
    if any(
        latest_entry["date"] <= match_day["date"] < target_date
        and match_day["matches"]
        for match_day in player["match_days"]
    ):
        return None
    return latest_entry["points"]


def point_observation_at_date(player, target_date):
    target = date.fromisoformat(target_date)
    history = player.get("point_history", [])
    anchors = [
        {
            "date": entry["date"],
            "points": entry["points"],
            "source": "aftt_point_history",
        }
        for entry in history
    ]
    if player.get("points_updated_on") and player.get("current_points") is not None:
        anchors.append(
            {
                "date": player["points_updated_on"],
                "points": player["current_points"],
                "source": "aftt_current_profile",
            }
        )
    if player.get("base_points_date") and player.get("base_points") is not None:
        anchors.append(
            {
                "date": player["base_points_date"],
                "points": player["base_points"],
                "source": "aftt_base_points",
            }
        )

    exact_anchors = [anchor for anchor in anchors if anchor["date"] == target_date]
    if exact_anchors:
        return exact_anchors[-1]

    earlier = [anchor for anchor in anchors if anchor["date"] < target_date]
    later = [anchor for anchor in anchors if anchor["date"] > target_date]
    if not earlier and not later:
        return {"date": target_date, "points": None, "source": None}

    earlier_anchor = max(earlier, key=lambda item: item["date"]) if earlier else None
    later_anchor = min(later, key=lambda item: item["date"]) if later else None
    if earlier_anchor and not any(
        earlier_anchor["date"] <= match_day["date"] < target_date
        and match_day["matches"]
        for match_day in player.get("match_days", [])
    ):
        return {
            "date": target_date,
            "points": earlier_anchor["points"],
            "source": earlier_anchor["source"],
        }

    if earlier_anchor and (
        not later_anchor
        or target - date.fromisoformat(earlier_anchor["date"])
        <= date.fromisoformat(later_anchor["date"]) - target
    ):
        anchor = earlier_anchor
        direction = 1
        event_start, event_end = anchor["date"], target_date
    else:
        anchor = later_anchor
        direction = -1
        event_start, event_end = target_date, anchor["date"]

    intervening_matches = [
        match
        for match_day in player.get("match_days", [])
        if event_start <= match_day["date"] < event_end
        for match in match_day["matches"]
    ]
    event_delta = sum(match["points_gained"] for match in intervening_matches)
    if intervening_matches:
        return {
            "date": target_date,
            "points": round(anchor["points"] + direction * event_delta, 1),
            "source": "match_delta_backtracking",
        }
    return {
        "date": target_date,
        "points": anchor["points"],
        "source": anchor["source"],
    }


def get_manual_point_correction(config, season, license_number):
    return (
        config.get("manual_point_corrections", {})
        .get(season, {})
        .get(str(license_number))
    )


def manual_point_state(player, correction, target_date):
    season_start = correction["season_start"]
    trusted_observation = correction["trusted_pre_reset_observation"]
    reset = correction["reset"]
    if target_date == season_start["date"]:
        return {
            "points": season_start["points"],
            "season_gain": 0.0,
            "raw_points": None,
            "source": "manual_point_correction",
        }
    if target_date == trusted_observation["date"]:
        return {
            "points": trusted_observation["points"],
            "season_gain": trusted_observation["season_gain"],
            "raw_points": reset["aftt_current_points"],
            "source": "manual_point_correction",
        }

    raw_observation = point_observation_at_date(player, target_date)
    if target_date < reset["date"]:
        return {
            "points": None,
            "season_gain": None,
            "raw_points": raw_observation["points"],
            "source": "manual_reset_history_unavailable",
        }
    if raw_observation["points"] is None:
        return {
            "points": None,
            "season_gain": None,
            "raw_points": None,
            "source": "manual_reset_history_unavailable",
        }

    season_gain = round(
        trusted_observation["season_gain"]
        + raw_observation["points"]
        - reset["aftt_current_points"],
        2,
    )
    return {
        "points": round(season_start["points"] + season_gain, 2),
        "season_gain": season_gain,
        "raw_points": raw_observation["points"],
        "source": "manual_point_correction",
    }


def manual_ranking_at_date(correction, target_date):
    if target_date < correction["reset"]["date"]:
        return correction["reset"]["from_ranking"]
    return correction["reset"]["to_ranking"]


def correct_snapshot_player(player, correction, target_date):
    raw_profile = player.get("profile", {})
    raw_points = player.get("current_points")
    player.setdefault("aftt_recalculated_points", raw_points)
    player.setdefault(
        "aftt_recalculated_base_points",
        player.get("base_points"),
    )
    player.setdefault(
        "aftt_recalculated_ranking",
        player.get("ranking"),
    )

    state = manual_point_state(raw_profile, correction, target_date)
    ranking_observed_on = (
        correction["season_start"]["date"]
        if target_date < correction["reset"]["date"]
        else correction["reset"]["date"]
    )
    player.update(
        {
            "ranking": manual_ranking_at_date(correction, target_date),
            "ranking_source": "manual_point_correction",
            "ranking_observed_on": ranking_observed_on,
            "base_points": correction["season_start"]["points"],
            "current_points": state["points"],
            "points_source": state["source"],
            "manual_point_correction": {
                "season_start": correction["season_start"],
                "trusted_pre_reset_observation": correction[
                    "trusted_pre_reset_observation"
                ],
                "reset": correction["reset"],
            },
        }
    )


def apply_manual_point_correction(
    player_report,
    player,
    correction,
    point_date,
    period_start,
    report_kind,
):
    state = manual_point_state(player, correction, point_date)
    reset_date = correction["reset"]["date"]
    season_start_points = correction["season_start"]["points"]
    ranking_observed_on = (
        correction["season_start"]["date"]
        if point_date < reset_date
        else reset_date
    )
    player_report.update(
        {
            "ranking": manual_ranking_at_date(correction, point_date),
            "ranking_source": "manual_point_correction",
            "ranking_observed_on": ranking_observed_on,
            "base_points": season_start_points,
            "season_start_points": season_start_points,
            "points_since_start": state["season_gain"],
            "points_delta_source": state["source"],
            "aftt_recalculated_points": state["raw_points"],
            "aftt_recalculated_base_points": correction["reset"][
                "aftt_base_points"
            ],
            "ranking_reset_on": reset_date,
        }
    )

    interval_delta_available = (
        period_start >= reset_date
        and point_date >= reset_date
        and state["points"] is not None
    )
    if report_kind in ("monthly", "period") and interval_delta_available:
        start_observation = point_observation_at_date(player, period_start)
        end_observation = point_observation_at_date(player, point_date)
        if (
            start_observation["points"] is not None
            and end_observation["points"] is not None
        ):
            interval_delta = round(
                end_observation["points"] - start_observation["points"],
                1,
            )
            player_report.update(
                {
                    "starting_points": start_observation["points"],
                    "current_points": state["points"],
                    "points_taken": interval_delta,
                    "snapshot_points_delta": interval_delta,
                    "progression_percent": (
                        round(
                            state["season_gain"] / season_start_points * 100,
                            1,
                        )
                        if state["season_gain"] is not None
                        and season_start_points
                        else None
                    ),
                    "points_reconciliation_delta": (
                        round(
                            interval_delta - player_report["match_points_delta"],
                            1,
                        )
                        if player_report.get("match_points_delta") is not None
                        else None
                    ),
                }
            )
            return

    if report_kind in ("monthly", "period"):
        player_report.update(
            {
                "starting_points": None,
                "current_points": state["points"],
                "points_taken": None,
                "snapshot_points_delta": None,
                "match_points_delta": None,
                "progression_percent": (
                    round(state["season_gain"] / season_start_points * 100, 1)
                    if state["season_gain"] is not None and season_start_points
                    else None
                ),
                "points_reconciliation_delta": None,
                "best_performance": None,
                "best_match_day": None,
                "match_events": [],
            }
        )
        return

    player_report["starting_points"] = season_start_points
    player_report["current_points"] = state["points"]
    player_report["points_taken"] = state["season_gain"]
    player_report["snapshot_points_delta"] = state["season_gain"]
    player_report["progression_percent"] = (
        round(state["season_gain"] / season_start_points * 100, 1)
        if state["season_gain"] is not None and season_start_points
        else None
    )
    player_report["points_reconciliation_delta"] = None

    if (
        correction["historical_match_points_recalculated"]
        and period_start < reset_date
    ):
        player_report.update(
            {
                "match_points_delta": None,
                "best_performance": None,
                "best_match_day": None,
                "match_events": [],
            }
        )


def points_update_summary(player_pages):
    missing_licenses = [
        player["license"]
        for player in player_pages
        if not player.get("points_updated_on")
    ]
    if missing_licenses:
        raise RuntimeError(
            "Cannot safely publish reports: AFTT point-update dates are missing "
            f"for licenses {', '.join(missing_licenses)}."
        )

    update_dates = [
        date.fromisoformat(player["points_updated_on"])
        for player in player_pages
    ]
    earliest_update = min(update_dates)
    latest_update = max(update_dates)
    return {
        "settled_through": (earliest_update - timedelta(days=1)).isoformat(),
        "points_updated_on": (
            earliest_update.isoformat()
            if earliest_update == latest_update
            else None
        ),
        "points_update_range": [
            earliest_update.isoformat(),
            latest_update.isoformat(),
        ],
    }


def validate_monthly_points_update(player_pages, expected_date):
    stale_licenses = [
        player["license"]
        for player in player_pages
        if player.get("points_updated_on") != expected_date
    ]
    if stale_licenses:
        raise RuntimeError(
            "Monthly reports are published only after AFTT updates every "
            f"profile on {expected_date}. Profiles not updated: "
            f"{', '.join(stale_licenses)}."
        )

    for player in player_pages:
        history_points = points_at_date(player, expected_date)
        current_points = player.get("current_points")
        if (
            history_points is not None
            and current_points is not None
            and abs(history_points - current_points) > 0.05
        ):
            raise RuntimeError(
                "AFTT's current points do not match its dated point history "
                f"for license {player['license']} on {expected_date}."
            )


def months_in_season(config, season, through_month):
    periods = config["seasons"][season]["periods"]
    active_periods = [
        period for period_id, period in periods.items() if period_id != "total"
    ] or list(periods.values())
    first_month = min(period["from"] for period in active_periods)[:7]
    months = []
    current_month = first_month
    while current_month <= through_month:
        try:
            month_bounds_for_season(config, season, current_month)
        except ValueError:
            pass
        else:
            months.append(current_month)
        current_month = next_month(current_month)
    return months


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
    latest_month = previous_month(today.strftime("%Y-%m"))
    capture_snapshot = today.day == 2 and month == latest_month
    if force_snapshot and not capture_snapshot:
        raise RuntimeError(
            "A monthly snapshot can only be created or replaced on the 2nd "
            "for the previous calendar month."
        )

    expected_update_date = today.replace(day=1).isoformat()
    if capture_snapshot:
        validate_monthly_points_update(player_pages, expected_update_date)

    prior_snapshot_for_month = load_snapshot(snapshot_path)
    snapshot_created = False
    if capture_snapshot and (prior_snapshot_for_month is None or force_snapshot):
        new_snapshot = {
            "meta": {
                "season": season,
                "month": month,
                "from": start_date,
                "to": end_date,
                "captured_on": today.isoformat(),
                "points_updated_on": expected_update_date,
                "ranking_observed_on": today.isoformat(),
                "source": "AFTT player profiles",
                "player_count": len(player_pages),
            },
            "players": [
                {
                    "license": player["license"],
                    "name": player["name"],
                    "ranking": player["ranking"],
                    "base_points": player["base_points"],
                    "current_points": player["current_points"],
                    "points_source": "aftt_current_profile",
                    "ranking_source": "aftt_current_profile",
                    "profile": dict(player),
                }
                for player in player_pages
            ],
        }
        snapshot, snapshot_created = save_snapshot(
            snapshot_path,
            new_snapshot,
            force=force_snapshot,
        )
    elif prior_snapshot_for_month:
        snapshot = prior_snapshot_for_month
    else:
        point_update_date = f"{next_month(month)}-01"
        historical_players = []
        historical_sources = set()
        for player in player_pages:
            observation = point_observation_at_date(player, point_update_date)
            historical_sources.add(observation["source"])
            historical_profile = {
                **player,
                "ranking": None,
                "current_points": observation["points"],
                "points_updated_on": point_update_date,
                "point_history": [
                    entry
                    for entry in player.get("point_history", [])
                    if entry["date"] <= point_update_date
                ],
                "match_days": [
                    match_day
                    for match_day in player.get("match_days", [])
                    if match_day["date"] < point_update_date
                ],
                "warnings": [],
            }
            historical_players.append(
                {
                    "license": player["license"],
                    "name": player["name"],
                    "ranking": None,
                    "ranking_source": "unavailable",
                    "base_points": player["base_points"],
                    "current_points": observation["points"],
                    "points_source": observation["source"],
                    "profile": historical_profile,
                }
            )
        snapshot_source = (
            "AFTT history with match-delta backtracking"
            if "match_delta_backtracking" in historical_sources
            else "AFTT point history"
            if historical_sources & {
                "aftt_point_history",
                "aftt_current_profile",
                "aftt_base_points",
            }
            else "unavailable"
        )
        snapshot = {
            "meta": {
                "season": season,
                "month": month,
                "from": start_date,
                "to": end_date,
                "points_updated_on": point_update_date,
                "ranking_observed_on": None,
                "source": snapshot_source,
                "recorded_on": today.isoformat(),
                "reconstructed": True,
                "ranking_threshold_source": None,
            },
            "players": historical_players,
        }
        snapshot, snapshot_created = save_snapshot(snapshot_path, snapshot)

    manual_correction_count = 0
    for snapshot_player in snapshot["players"]:
        correction = get_manual_point_correction(
            config,
            season,
            snapshot_player["license"],
        )
        if correction:
            correct_snapshot_player(
                snapshot_player,
                correction,
                snapshot["meta"]["points_updated_on"],
            )
            manual_correction_count += 1
    if manual_correction_count:
        snapshot["meta"]["manual_point_correction_count"] = (
            manual_correction_count
        )
        write_json(snapshot_path, snapshot)

    snapshot_players = {
        player["license"]: player for player in snapshot["players"]
    }
    snapshot_source = snapshot["meta"].get("source", "archived snapshot")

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
                "points_taken": None,
                "match_points_delta": 0.0,
                "progression_percent": None,
                "best_performance": None,
                "best_opponent_beaten": None,
                "best_match_day": None,
                "match_events": [],
                "winning_streak": 0,
            }
        statistics["ranking"] = snapshot_player["ranking"]
        statistics["base_points"] = snapshot_player["base_points"]
        statistics["current_points"] = snapshot_player["current_points"]

        current_points = snapshot_player["current_points"]
        if prior_player and prior_player.get("current_points") is not None:
            prior_points = prior_player["current_points"]
            prior_points_source = "archived_snapshot"
        else:
            prior_observation = point_observation_at_date(player, start_date)
            prior_points = prior_observation["points"]
            prior_points_source = prior_observation["source"]
        current_observation = point_observation_at_date(
            player,
            snapshot["meta"].get("points_updated_on", f"{next_month(month)}-01"),
        )
        configured_season_start = min(
            period["from"]
            for period_id, period in config["seasons"][season]["periods"].items()
            if period_id != "total"
        )
        season_start = player.get("base_points_date") or configured_season_start
        season_start_points = point_observation_at_date(player, season_start)["points"]
        match_points_delta = statistics.get("match_points_delta")
        statistics["starting_points"] = prior_points
        statistics["snapshot_points_delta"] = (
            round(current_points - prior_points, 1)
            if current_points is not None and prior_points is not None
            else None
        )
        statistics["points_taken"] = statistics["snapshot_points_delta"]
        statistics["match_points_delta"] = match_points_delta
        statistics["progression_percent"] = (
            round(
                (current_points - season_start_points) / season_start_points * 100,
                1,
            )
            if current_points is not None and season_start_points
            else None
        )
        point_sources = {prior_points_source, current_observation["source"]}
        if "match_delta_backtracking" in point_sources:
            statistics["points_delta_source"] = "match_delta_backtracking"
        elif len(point_sources - {None}) == 1:
            statistics["points_delta_source"] = next(iter(point_sources - {None}))
        elif None not in point_sources:
            statistics["points_delta_source"] = "mixed_point_sources"
        else:
            statistics["points_delta_source"] = None
        statistics["points_reconciliation_delta"] = (
            round(
                statistics["snapshot_points_delta"] - match_points_delta,
                1,
            )
            if statistics["snapshot_points_delta"] is not None
            and match_points_delta is not None
            else None
        )
        statistics["points_since_start"] = (
            round(current_points - season_start_points, 1)
            if current_points is not None
            and season_start_points is not None
            else None
        )
        statistics["season_start_points"] = season_start_points
        statistics["ranking_previous"] = (
            prior_player["ranking"] if prior_player else None
        )
        statistics["ranking_trend"] = rank_trend(
            statistics["ranking_previous"],
            snapshot_player["ranking"],
        )
        statistics["promotion_estimate"] = estimate_promotion(
            statistics["ranking_trend"],
            statistics["snapshot_points_delta"],
        )
        correction = get_manual_point_correction(
            config,
            season,
            player["license"],
        )
        if correction:
            apply_manual_point_correction(
                statistics,
                player,
                correction,
                snapshot["meta"]["points_updated_on"],
                start_date,
                "monthly",
            )
            statistics["ranking_trend"] = rank_trend(
                statistics["ranking_previous"],
                statistics["ranking"],
            )
            statistics["promotion_estimate"] = estimate_promotion(
                statistics["ranking_trend"],
                statistics["points_taken"],
            )
        report_players.append(statistics)

    period_id = f"monthly-{month}"
    historical_source = snapshot["meta"].get("ranking_observed_on") is None
    points_delta_sources = sorted(
        {
            player["points_delta_source"]
            for player in report_players
            if player.get("points_delta_source")
        }
    )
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
            "snapshot_date": snapshot["meta"].get(
                "captured_on",
                snapshot["meta"].get("points_updated_on"),
            ),
            "snapshot_source": snapshot_source,
            "points_updated_on": snapshot["meta"].get("points_updated_on"),
            "ranking_observed_on": snapshot["meta"].get(
                "ranking_observed_on"
            ),
            "ranking_history_available": not historical_source,
            "points_delta_sources": points_delta_sources,
            "comparison_month": (
                prior_month
                if prior_snapshot
                or any(
                    player["points_delta_source"] is not None
                    for player in report_players
                )
                else None
            ),
            "player_count": sum(player["matches"] > 0 for player in report_players),
            "player_count_without_matches": sum(
                player["matches"] == 0 for player in report_players
            ),
            "failed_licenses": [],
            "warning_count": sum(
                len(player["warnings"]) for player in player_pages
            ),
            "manual_point_correction_count": manual_correction_count,
        },
        "awards": (
            calculate_awards(
                report_players,
                config.get("minimum_ratio_matches", 8),
            )
            if report_players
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
    if historical_source:
        status = f"reconstructed from {snapshot_source}"
    else:
        status = "created" if snapshot_created else "preserved"
    print(
        f"{season} / {period_id}: {len(report_players)} players; "
        f"point source {status}"
    )


def generate_period_reports(
    config,
    reports_to_generate,
    player_pages,
    failed_licenses,
    today,
    update_summary,
):
    club = config["club"]
    settled_through = update_summary["settled_through"]
    for season, period_id, period in reports_to_generate:
        effective_end = min(period["to"], settled_through)
        if effective_end < period["from"]:
            print(f"{season} / {period_id}: no settled match data yet")
            continue

        season_period_start = min(
            item["from"]
            for item_id, item in config["seasons"][season]["periods"].items()
            if item_id != "total"
        )
        season_start_report = (
            period_id == "total" or period["from"] == season_period_start
        )
        players = []
        manual_correction_count = 0
        for player in player_pages:
            player_report = calculate_period_statistics(
                player,
                period["from"],
                effective_end,
            )
            if player_report is None:
                continue

            point_start_date = (
                player.get("base_points_date")
                or season_period_start
                if season_start_report
                else period["from"]
            )
            start_observation = point_observation_at_date(player, point_start_date)
            season_start_point_date = (
                player.get("base_points_date") or season_period_start
            )
            season_start_observation = point_observation_at_date(
                player,
                season_start_point_date,
            )
            point_update_date = player.get("points_updated_on")
            end_observation = (
                point_observation_at_date(player, point_update_date)
                if point_update_date
                else {"points": None, "source": None}
            )
            start_points = start_observation["points"]
            end_points = end_observation["points"]
            season_start_points = season_start_observation["points"]
            points_delta = (
                round(end_points - start_points, 1)
                if start_points is not None and end_points is not None
                else None
            )
            season_points_delta = (
                round(end_points - season_start_points, 1)
                if end_points is not None and season_start_points is not None
                else None
            )
            match_points_delta = player_report["match_points_delta"]
            player_report.update(
                {
                    "starting_points": start_points,
                    "season_start_points": season_start_points,
                    "current_points": end_points,
                    "points_taken": points_delta,
                    "points_since_start": season_points_delta,
                    "progression_percent": (
                        round(
                            season_points_delta / season_start_points * 100,
                            1,
                        )
                        if season_points_delta is not None
                        and season_start_points
                        else None
                    ),
                    "points_reconciliation_delta": (
                        round(points_delta - match_points_delta, 1)
                        if points_delta is not None
                        and point_start_date == period["from"]
                        else None
                    ),
                    "points_delta_source": (
                        start_observation["source"]
                        if start_observation["source"] == end_observation["source"]
                        else "mixed_point_sources"
                        if start_observation["source"] and end_observation["source"]
                        else None
                    ),
                    "ranking_observed_on": today.isoformat(),
                }
            )
            correction = get_manual_point_correction(
                config,
                season,
                player["license"],
            )
            if correction:
                apply_manual_point_correction(
                    player_report,
                    player,
                    correction,
                    point_update_date,
                    point_start_date,
                    "season" if season_start_report else "period",
                )
                player_report["season_start_points"] = correction[
                    "season_start"
                ]["points"]
                manual_correction_count += 1
            players.append(player_report)

        points_delta_sources = sorted(
            {
                player["points_delta_source"]
                for player in players
                if player.get("points_delta_source")
            }
        )
        provisional = today < date.fromisoformat(period["publication"])
        report = {
            "meta": {
                "club": club,
                "club_name": config.get("club_name", club),
                "season": season,
                "period": period_id,
                "label": period["label"],
                "from": period["from"],
                "to": effective_end,
                "period_to": period["to"],
                "matches_through": effective_end,
                "publication": period["publication"],
                "provisional": provisional,
                "generated": today.isoformat(),
                "points_updated_on": update_summary["points_updated_on"],
                "points_update_range": update_summary["points_update_range"],
                "ranking_observed_on": today.isoformat(),
                "points_delta_sources": points_delta_sources,
                "player_count": len(players),
                "player_count_without_matches": len(player_pages) - len(players),
                "failed_licenses": failed_licenses,
                "warning_count": sum(
                    len(player["warnings"]) for player in player_pages
                ),
                "manual_point_correction_count": manual_correction_count,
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
            f"{season} / {period_id}: {len(players)} players - "
            f"{status}, matches through {effective_end}"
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
            if monthly_month > latest_month:
                raise ValueError(
                    f"Month {monthly_month} has not been completed yet."
                )
            if arguments.force_snapshot and (
                today.day != 2 or monthly_month != latest_month
            ):
                raise ValueError(
                    "A snapshot can only be created or replaced on the 2nd "
                    "for the previous calendar month."
                )
        except ValueError as error:
            sys.exit(str(error))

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

    try:
        if arguments.monthly:
            latest_month = previous_month(today.strftime("%Y-%m"))
            is_snapshot_day = today.day == 2 and monthly_month == latest_month
            update_summary = None
            if is_snapshot_day:
                update_summary = points_update_summary(player_pages)
                validate_monthly_points_update(
                    player_pages,
                    today.replace(day=1).isoformat(),
                )
            elif not arguments.month:
                update_summary = points_update_summary(player_pages)

            months_to_generate = (
                [monthly_month]
                if arguments.month
                else months_in_season(
                    config,
                    monthly_season,
                    monthly_month,
                )
            )
            for report_month in months_to_generate:
                generate_monthly_report(
                    config,
                    monthly_season,
                    report_month,
                    player_pages,
                    failed_licenses,
                    today,
                    force_snapshot=(
                        arguments.force_snapshot and report_month == monthly_month
                    ),
                )

            if not arguments.month:
                if update_summary is None:
                    update_summary = points_update_summary(player_pages)
                generate_period_reports(
                    config,
                    reports_to_generate,
                    player_pages,
                    failed_licenses,
                    today,
                    update_summary,
                )
        else:
            update_summary = points_update_summary(player_pages)
            generate_period_reports(
                config,
                reports_to_generate,
                player_pages,
                failed_licenses,
                today,
                update_summary,
            )
    except (RuntimeError, ValueError) as error:
        sys.exit(str(error))

    update_index()
