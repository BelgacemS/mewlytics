from collections.abc import Callable
from datetime import UTC, datetime

import httpx2
import pytest

from ingestion.client import LimitlessClient

Handler = Callable[[httpx2.Request], httpx2.Response]


class FakeTime:
    """A clock that only moves when the client sleeps."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def clock(self) -> float:
        return self.now


def make_client(handler: Handler, time: FakeTime, **kwargs) -> LimitlessClient:
    return LimitlessClient(
        transport=httpx2.MockTransport(handler),
        sleep=time.sleep,
        clock=time.clock,
        **kwargs,
    )


def tournament(day: int) -> dict:
    return {"id": f"t{day}", "date": f"2026-11-{day:02d}T10:00:00.000Z", "players": 8}


def test_pagination_stops_at_since() -> None:
    days = [28, 27, 26, 25, 24, 23, 22]
    pages: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        page = int(request.url.params["page"])
        pages.append(request.url.params["page"])
        assert request.url.params["format"] == "M-C"
        return httpx2.Response(
            200, json=[tournament(d) for d in days[(page - 1) * 2 : page * 2]]
        )

    with make_client(handler, FakeTime()) as client:
        since = datetime(2026, 11, 25, tzinfo=UTC)
        found = [
            t["id"] for t in client.tournaments(format="M-C", since=since, page_size=2)
        ]
    assert found == ["t28", "t27", "t26", "t25"]
    assert pages == ["1", "2", "3"]


def test_pagination_stops_on_short_page() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=[tournament(28)])

    with make_client(handler, FakeTime()) as client:
        since = datetime(2026, 1, 1, tzinfo=UTC)
        assert (
            len(list(client.tournaments(format="M-C", since=since, page_size=2))) == 1
        )


def test_requests_are_spaced() -> None:
    time = FakeTime()
    with make_client(lambda r: httpx2.Response(200, json={}), time) as client:
        for _ in range(3):
            client.details("t1")
    assert time.sleeps == [6.0, 6.0]


def test_retry_after_429() -> None:
    responses = iter(
        [
            httpx2.Response(429, headers={"retry-after": "42"}),
            httpx2.Response(200, json={"id": "t1"}),
        ]
    )
    time = FakeTime()
    with make_client(lambda r: next(responses), time) as client:
        assert client.details("t1") == {"id": "t1"}
    assert 42.0 in time.sleeps


def test_waits_for_reset_when_quota_is_spent() -> None:
    headers = {"ratelimit": '"50-in-5min"; r=0; t=120'}
    time = FakeTime()
    with make_client(
        lambda r: httpx2.Response(200, json=[], headers=headers), time
    ) as client:
        client.pairings("t1")
    assert time.sleeps == [120.0]


def test_server_errors_retried_then_raised() -> None:
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return httpx2.Response(503)

    with (
        make_client(handler, FakeTime(), max_attempts=3) as client,
        pytest.raises(httpx2.HTTPStatusError),
    ):
        client.standings("t1")
    assert len(calls) == 3


def test_network_error_retried() -> None:
    attempts = iter(
        [httpx2.ConnectError("down"), httpx2.Response(200, json=[{"player": "a"}])]
    )

    def handler(request: httpx2.Request) -> httpx2.Response:
        outcome = next(attempts)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    with make_client(handler, FakeTime()) as client:
        assert client.standings("t1") == [{"player": "a"}]


def test_client_errors_not_retried() -> None:
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return httpx2.Response(404)

    with (
        make_client(handler, FakeTime()) as client,
        pytest.raises(httpx2.HTTPStatusError),
    ):
        client.details("missing")
    assert len(calls) == 1
