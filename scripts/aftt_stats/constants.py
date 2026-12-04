import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "config.json"
OUTPUT_DIRECTORY = Path(
    os.environ.get("AFTT_OUTPUT_DIRECTORY", ROOT / ".cache" / "aftt-reports")
)
BASE_URL = "https://data.aftt.be"
HEADERS = {"User-Agent": "StatsClubAFTT/2.0 (internal club statistics)"}
REQUEST_PAUSE_SECONDS = 0.5
MAX_WORKERS = 3
