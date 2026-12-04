import json
from datetime import datetime, timezone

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
