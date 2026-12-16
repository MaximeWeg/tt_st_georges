import ast
import json
import re
from datetime import datetime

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


def parse_date(value):
    value = value.strip()
    for date_format in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(value, date_format).date().isoformat()
        except ValueError:
            continue
    return None


def parse_history_array(name, page):
    match = re.search(
        rf"\b{name}\s*=\s*(\[[^\]]*\])",
        page,
        re.DOTALL,
    )
    if not match:
        return None

    raw_array = match.group(1)
    try:
        values = json.loads(raw_array)
    except json.JSONDecodeError:
        try:
            values = ast.literal_eval(raw_array)
        except (SyntaxError, ValueError):
            return None
    return values if isinstance(values, list) else None


def parse_point_history(page):
    labels = parse_history_array("historyLabels", page)
    points = parse_history_array("historyPoints", page)
    if labels is None and points is None:
        return [], []
    if labels is None or points is None or len(labels) != len(points):
        return [], ["AFTT points history labels and values are incomplete."]

    history = []
    for label, value in zip(labels, points):
        iso_date = parse_date(str(label))
        try:
            points_value = parse_number(str(value))
        except ValueError:
            iso_date = None
            points_value = None
        if iso_date is None or points_value is None:
            return [], ["AFTT points history contains an invalid entry."]
        history.append({"date": iso_date, "points": points_value})

    return history, []


def parse_points_updated_on(text):
    match = re.search(
        r"Mise à jour\s*:\s*(\d{2}/\d{2}/\d{2,4})",
        text,
    )
    return parse_date(match.group(1)) if match else None


def parse_base_points_date(text):
    match = re.search(
        r"Points de base\s*[\d\s\u202f\u00a0,]+\s*Après retrait de la dérive au\s*"
        r"(\d{2}/\d{2}/\d{4})",
        text,
        re.IGNORECASE,
    )
    return parse_date(match.group(1)) if match else None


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
    point_history, history_warnings = parse_point_history(page)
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
    warnings.extend(history_warnings)

    return {
        "license": license_number,
        "name": name,
        "ranking": ranking,
        "current_points": current_points,
        "base_points": base_points,
        "base_points_date": parse_base_points_date(flat_text),
        "points_updated_on": parse_points_updated_on(flat_text),
        "point_history": point_history,
        "match_days": match_days,
        "warnings": warnings,
    }
