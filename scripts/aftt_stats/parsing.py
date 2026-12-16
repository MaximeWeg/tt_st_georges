import re

from bs4 import BeautifulSoup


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
            points_gained_match = re.fullmatch(
                r"([+-]\d+(?:\.\d+)?|\+\-0(?:\.0+)?) pts",
                lines[line_index + 2],
            )
            if opponent_points and points_gained_match:
                first_score, second_score = map(int, line.split("-"))
                current_day["matches"].append(
                    {
                        "opponent": lines[line_index - 2].title(),
                        "opponent_ranking": lines[line_index - 1],
                        "score": line,
                        "won": first_score > second_score,
                        "opponent_points": float(opponent_points.group(1)),
                        "points_gained": (
                            0.0
                            if points_gained_match.group(1).startswith("+-")
                            else float(points_gained_match.group(1))
                        ),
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
