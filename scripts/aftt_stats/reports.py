import json
from datetime import date, datetime, timezone

from .constants import OUTPUT_DIRECTORY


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


def load_snapshot(path):
    if not path.exists():
        return None

    snapshot = load_json(path)
    if (
        not snapshot
        or not isinstance(snapshot.get("meta"), dict)
        or not isinstance(snapshot.get("players"), list)
    ):
        raise ValueError(f"Existing snapshot is invalid and was not changed: {path}")
    return snapshot


def save_snapshot(path, snapshot, force=False):
    if path.exists() and not force:
        return load_snapshot(path), False

    write_json(path, snapshot)
    return snapshot, True


def update_index(today=None):
    today = today or datetime.now(timezone.utc).date()
    index = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seasons": {},
    }

    for report_path in sorted(OUTPUT_DIRECTORY.glob("*/*.json")):
        report = load_json(report_path)
        if not report or "meta" not in report:
            continue
        meta = report["meta"]
        if date.fromisoformat(meta["from"]) > today:
            continue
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
