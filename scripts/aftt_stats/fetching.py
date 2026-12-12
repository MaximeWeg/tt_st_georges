import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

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
        except requests.RequestException as error:
            if attempt == attempts - 1:
                raise
            response = error.response
            if response is not None and response.status_code in (429, 503):
                retry_after = response.headers.get("Retry-After")
                if retry_after:
                    try:
                        delay = max(0, float(retry_after))
                    except ValueError:
                        try:
                            retry_at = parsedate_to_datetime(retry_after)
                            if retry_at.tzinfo is None:
                                retry_at = retry_at.replace(tzinfo=timezone.utc)
                            delay = max(
                                0,
                                (retry_at - datetime.now(timezone.utc)).total_seconds(),
                            )
                        except (TypeError, ValueError, OverflowError):
                            delay = 15 * (2**attempt)
                else:
                    delay = 15 * (2**attempt)
            else:
                delay = 2 * (attempt + 1)
            time.sleep(delay)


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
