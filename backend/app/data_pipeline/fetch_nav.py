"""Fetch NAV data from AMFI (Association of Mutual Funds in India).

AMFI exposes two plain-text endpoints used here (no undocumented APIs):

* NAVAll.txt – latest published NAV for every open/close/interval scheme.
* DownloadNAVHistoryReport_Po.aspx – historical NAV report filtered by AMC id
  (`mf`), scheme type (`tp`) and a date range. The portal accepts at most
  90 days per request, so history is downloaded in chunks.

The downloader is deliberately polite: small delay between requests, retries
with exponential backoff, strict validation of the returned payload and a
descriptive error when AMFI returns an HTML error page instead of data.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import httpx

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

HISTORY_HEADER_PREFIX = "Scheme Code;"
NAV_ALL_HEADER_PREFIX = "Scheme Code;"
_DATE_FMT = "%d-%b-%Y"
_RETRY_STATUS = {429, 500, 502, 503, 504}


class AMFIFetchError(RuntimeError):
    """Raised when AMFI cannot be reached or returns an unusable payload."""


@dataclass
class FetchStats:
    url: str
    fetched_at: datetime
    bytes_received: int
    attempts: int
    chunks_fetched: int = 0
    chunks_failed: int = 0
    failures: list[dict] = field(default_factory=list)


def _headers() -> dict[str, str]:
    return {
        "User-Agent": "FundLens/1.0 (educational mutual fund analytics; respectful AMFI downloader)",
        "Accept": "text/plain, text/csv, */*;q=0.5",
    }


def _request(url: str, *, params: dict | None = None, max_attempts: int = 3) -> httpx.Response:
    settings = get_settings()
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            with httpx.Client(
                timeout=settings.amfi_request_timeout_seconds,
                follow_redirects=False,
                headers=_headers(),
            ) as client:
                response = client.get(url, params=params)
            if response.status_code in _RETRY_STATUS:
                last_error = AMFIFetchError(f"AMFI returned HTTP {response.status_code}")
                if attempt < max_attempts:
                    time.sleep(min(2 ** attempt, 10))
                    continue
                raise last_error
            if response.status_code != 200:
                raise AMFIFetchError(f"AMFI returned HTTP {response.status_code} for {response.request.url}")
            return response
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_error = exc
            if attempt < max_attempts:
                time.sleep(min(2 ** attempt, 10))
                continue
            raise AMFIFetchError(f"Network error talking to AMFI: {exc}") from exc
    raise AMFIFetchError(f"AMFI request failed: {last_error}")


def _decode(response: httpx.Response) -> str:
    content = response.content
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def _looks_like_data(text: str, prefix: str) -> bool:
    return text.lstrip()[: len(prefix) + 20].startswith(prefix)


def fetch_nav_all() -> tuple[str, FetchStats]:
    """Download the latest NAV master file for all schemes."""
    settings = get_settings()
    response = _request(settings.amfi_nav_all_url)
    text = _decode(response)
    if not _looks_like_data(text, NAV_ALL_HEADER_PREFIX):
        raise AMFIFetchError("NAVAll.txt did not return the expected AMFI text format")
    stats = FetchStats(url=str(response.request.url), fetched_at=datetime.now(timezone.utc), bytes_received=len(response.content), attempts=1)
    return text, stats


def format_amfi_date(value: date) -> str:
    return value.strftime(_DATE_FMT)


def iter_date_chunks(from_date: date, to_date: date, *, max_days: int | None = None) -> list[tuple[date, date]]:
    """Split [from_date, to_date] into inclusive chunks of at most `max_days`."""
    settings = get_settings()
    limit = max_days or settings.amfi_history_max_days
    if limit < 1:
        raise ValueError("max_days must be positive")
    if from_date > to_date:
        raise ValueError("from_date must be on or before to_date")
    chunks: list[tuple[date, date]] = []
    cursor = from_date
    while cursor <= to_date:
        end = min(cursor + timedelta(days=limit - 1), to_date)
        chunks.append((cursor, end))
        cursor = end + timedelta(days=1)
    return chunks


def fetch_history(
    *,
    amc_id: int,
    from_date: date,
    to_date: date,
    scheme_type: str = "1",
    attempts: int = 3,
) -> tuple[str, FetchStats]:
    """Download the historical NAV report for one AMC and date range (<= 90 days)."""
    settings = get_settings()
    if (to_date - from_date).days + 1 > settings.amfi_history_max_days:
        raise ValueError(f"AMFI history requests are limited to {settings.amfi_history_max_days} days")
    params = {
        "mf": str(amc_id),
        "tp": scheme_type,
        "frmdt": format_amfi_date(from_date),
        "todt": format_amfi_date(to_date),
    }
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            response = _request(settings.amfi_history_url, params=params, max_attempts=2)
            text = _decode(response)
            if not _looks_like_data(text, HISTORY_HEADER_PREFIX):
                snippet = re.sub(r"\s+", " ", text[:160])
                raise AMFIFetchError(
                    f"AMFI history endpoint returned an unexpected payload for mf={amc_id} "
                    f"({from_date}..{to_date}): {snippet[:120]!r}"
                )
            stats = FetchStats(
                url=str(response.request.url),
                fetched_at=datetime.now(timezone.utc),
                bytes_received=len(response.content),
                attempts=attempt,
                chunks_fetched=1,
            )
            return text, stats
        except AMFIFetchError as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(min(3 * attempt, 15))
    raise AMFIFetchError(str(last_error))
