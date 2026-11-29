"""Client of the public Limitless API (no key needed for tournament data).

Limitless announces its quota in RateLimit headers, e.g.
    ratelimit: "50-in-5min"; r=45; t=261
(r requests left, t seconds before the window resets; read on 2026-11-29).
50 requests per 5 minutes is one every 6 s on average, hence the default
spacing. The client also waits for the reset when r reaches 0.
"""

import re
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from types import TracebackType
from typing import Any, Self

import httpx2

from ingestion.parsing import Json, parse_date

BASE_URL = "https://play.limitlesstcg.com/api"
MIN_INTERVAL = 6.0
_QUOTA = re.compile(r"\br=(\d+).*?\bt=(\d+)")


def _quota(response: httpx2.Response) -> tuple[int, int] | None:
    """(requests left, seconds before reset) from the ratelimit header."""
    match = _QUOTA.search(response.headers.get("ratelimit", ""))
    return (int(match[1]), int(match[2])) if match else None


class LimitlessClient:
    def __init__(
        self,
        *,
        base_url: str = BASE_URL,
        min_interval: float = MIN_INTERVAL,
        max_attempts: int = 5,
        timeout: float = 30.0,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = httpx2.Client(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            headers={"User-Agent": "mewlytics-ingestion"},
        )
        self._min_interval = min_interval
        self._max_attempts = max_attempts
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._http.close()

    def _pace(self) -> None:
        if self._last_request is not None:
            wait = self._last_request + self._min_interval - self._clock()
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._clock()

    def _retry_delay(self, response: httpx2.Response | None, attempt: int) -> float:
        if response is not None:
            retry_after = response.headers.get("retry-after", "")
            if retry_after.isdigit():
                return float(retry_after)
            if (quota := _quota(response)) is not None and quota[0] == 0:
                return float(quota[1])
        return min(60.0, self._min_interval * 2**attempt)

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """GET path as JSON, retrying on 429, 5xx and network errors."""
        for attempt in range(1, self._max_attempts + 1):
            self._pace()
            last = attempt == self._max_attempts
            try:
                response = self._http.get(path, params=params)
            except httpx2.TransportError:
                if last:
                    raise
                self._sleep(self._retry_delay(None, attempt))
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if last:
                    response.raise_for_status()
                self._sleep(self._retry_delay(response, attempt))
                continue
            response.raise_for_status()
            if (quota := _quota(response)) is not None and quota[0] == 0:
                self._sleep(quota[1])
            return response.json()
        raise AssertionError("unreachable")

    def tournaments(
        self, *, format: str, since: datetime, game: str = "VGC", page_size: int = 100
    ) -> Iterator[Json]:
        """Tournaments scheduled at or after since, most recent first.

        Pages start at 1. The list is sorted by date, most recent first
        (checked on 627 M-C tournaments), so paging stops at the first
        tournament older than since.
        """
        page = 1
        while True:
            batch = self._get(
                "/tournaments",
                {"game": game, "format": format, "limit": page_size, "page": page},
            )
            for tournament in batch:
                if parse_date(tournament["date"]) < since:
                    return
                yield tournament
            if len(batch) < page_size:
                return
            page += 1

    def details(self, tournament_id: str) -> Json:
        return self._get(f"/tournaments/{tournament_id}/details")

    def standings(self, tournament_id: str) -> list[Json]:
        return self._get(f"/tournaments/{tournament_id}/standings")

    def pairings(self, tournament_id: str) -> list[Json]:
        return self._get(f"/tournaments/{tournament_id}/pairings")
