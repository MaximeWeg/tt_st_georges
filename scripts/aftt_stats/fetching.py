import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from .constants import BASE_URL, HEADERS, MAX_WORKERS, REQUEST_PAUSE_SECONDS
from .parsing import parse_player_page


_thread_local = threading.local()


def _get_session():
    if not hasattr(_thread_local, "session"):
        _thread_local.session = requests.Session()
    return _thread_local.session


def fetch_text(url, attempts=3):
    session = _get_session()
    for attempt in range(attempts):
        try:
            response = session.get(url, headers=HEADERS, timeout=30)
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


def fetch_player_pages(licenses):
    def fetch_player(license_number):
        try:
            page = fetch_text(
                f"{BASE_URL}/tools/fiche.php?licenceID={license_number}"
            )
            return parse_player_page(license_number, page), None
        except Exception as error:
            return None, error
        finally:
            time.sleep(REQUEST_PAUSE_SECONDS)

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        return list(executor.map(fetch_player, licenses))
