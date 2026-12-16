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
        event = points_by_match_day.setdefault(
            key,
            {"points_gained": 0.0, "matches": 0},
        )
        event["points_gained"] += match["points_gained"]
        event["matches"] += 1
    (best_day, best_location), best_day_gain = max(
        points_by_match_day.items(),
        key=lambda item: item[1]["points_gained"],
    )
    match_events = [
        {
            "date": event_date,
            "location": location,
            "points_gained": round(event["points_gained"], 1),
            "matches": event["matches"],
        }
        for (event_date, location), event in sorted(points_by_match_day.items())
    ]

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
        "base_points": player["base_points"],
        "current_points": player["current_points"],
        "matches": wins + losses,
        "wins": wins,
        "losses": losses,
        "win_ratio": round(wins / (wins + losses), 3),
        "starting_points": None,
        "points_taken": None,
        "match_points_delta": round(points_taken, 1),
        "progression_percent": None,
        "best_performance": best_performance,
        "best_opponent_beaten": best_opponent_beaten,
        "best_match_day": {
            "points_gained": round(best_day_gain["points_gained"], 1),
            "date": best_day,
            "location": best_location,
        },
        "match_events": match_events,
        "winning_streak": longest_streak,
    }


def format_iso_date(iso_date):
    return f"{iso_date[8:10]}/{iso_date[5:7]}/{iso_date[:4]}"


def format_signed_number(value, decimal_places=1):
    return f"{value:+.{decimal_places}f}".replace(".", ",")


def point_progression_detail(player):
    starting_points = player.get("starting_points")
    points_taken = player.get("points_taken")
    if starting_points is None or points_taken is None:
        return ""
    precision = (
        2
        if player.get("points_delta_source") == "manual_point_correction"
        else 0
    )
    return (
        f"{starting_points:.{precision}f} -> "
        f"{starting_points + points_taken:.{precision}f}"
    )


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
            "title": "Largest AFTT point progression",
            "rule": (
                "Change in AFTT total between dated records; "
                "match deltas are reported separately."
            ),
            "top": build_ranking(
                players,
                lambda player: player["points_taken"],
                lambda player: player["points_taken"],
                lambda player: (
                    format_signed_number(
                        player["points_taken"],
                        2
                        if player.get("points_delta_source")
                        == "manual_point_correction"
                        else 1,
                    )
                    + " pts"
                ),
                point_progression_detail,
            ),
        },
        "progression": {
            "title": "Best season progression",
            "rule": "Cumulative points gained since season start, minimum 5 matches.",
            "top": build_ranking(
                players,
                lambda player: player["progression_percent"],
                lambda player: player["progression_percent"],
                lambda player: format_signed_number(player["progression_percent"]) + " %",
                lambda player: (
                    f"{format_signed_number(player['points_since_start'], 2 if player.get('points_delta_source') == 'manual_point_correction' else 0)} pts "
                    f"- start {player['season_start_points']:.2f}"
                    if player.get("points_since_start") is not None
                    and player.get("season_start_points") is not None
                    else ""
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
                    (
                        player["best_performance"]["points_gained"],
                        player["best_performance"]["opponent_points"],
                    )
                    if player["best_performance"]
                    else None
                ),
                lambda player: player["best_performance"]["points_gained"],
                lambda player: format_signed_number(
                    player["best_performance"]["points_gained"], 0
                ) + " pts",
                lambda player: (
                    f"{player['best_performance']['score']} against "
                    f"{player['best_performance']['opponent']} "
                    f"({player['best_performance']['opponent_ranking']}, "
                    f"{player['best_performance']['opponent_points']:.0f} pts)"
                ),
                filter_players=lambda player: player["best_performance"] is not None,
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
                filter_players=lambda player: player["best_opponent_beaten"] is not None,
            ),
        },
        "match_day": {
            "title": "Best match day",
            "rule": "Largest point gain during a single match day.",
            "top": build_ranking(
                players,
                lambda player: player["best_match_day"]["points_gained"],
                lambda player: player["best_match_day"]["points_gained"],
                lambda player: format_signed_number(
                    player["best_match_day"]["points_gained"], 0
                ) + " pts",
                lambda player: (
                    f"{format_iso_date(player['best_match_day']['date'])} "
                    f"- {player['best_match_day']['location']}"
                ),
                filter_players=lambda player: player["best_match_day"] is not None,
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
                filter_players=lambda player: player["matches"] > 0,
            ),
        },
    }
