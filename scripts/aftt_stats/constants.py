from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "config.json"
OUTPUT_DIRECTORY = ROOT / "site" / "data"
BASE_URL = "https://data.aftt.be"
HEADERS = {"User-Agent": "StatsClubAFTT/2.0 (internal club statistics)"}
REQUEST_PAUSE_SECONDS = 0.5
MAX_WORKERS = 3
