import logging
from datetime import UTC, datetime

import grpc
import httpx2
import pytest

from ingestion.__main__ import main, refresh_analytics
from ingestion.client import LimitlessClient
from ingestion.convert import to_proto
from ingestion.parsing import parse_tournament
from ingestion.species import SpeciesMap
from ingestion.tournaments import load_tournaments
from mewlytics.v1 import catalog_pb2 as pb

NOW = datetime(2027, 1, 1, tzinfo=UTC)
SINCE = datetime(2026, 9, 12, tzinfo=UTC)
NAMES = ("swiss-bracket", "mixed-modes")


class FakeCatalog:
    """Keeps the last upsert of each tournament, like catalog does."""

    def __init__(self, error: grpc.StatusCode | None = None) -> None:
        self.tournaments: dict[str, pb.Tournament] = {}
        self.error = error

    def UpsertTournament(
        self, request: pb.UpsertTournamentRequest
    ) -> pb.UpsertTournamentResponse:
        if self.error is not None:
            raise FakeRpcError(self.error)
        t = request.tournament
        created = t.external_id not in self.tournaments
        self.tournaments[t.external_id] = t
        return pb.UpsertTournamentResponse(
            id=list(self.tournaments).index(t.external_id) + 1,
            created=created,
            entries=len(t.entries),
            matches=len(t.matches),
        )

    def counts(self) -> tuple[int, int]:
        return len(self.tournaments), sum(
            len(t.matches) for t in self.tournaments.values()
        )


class FakeRpcError(grpc.RpcError):
    def __init__(self, code: grpc.StatusCode) -> None:
        self._code = code

    def code(self) -> grpc.StatusCode:
        return self._code

    def details(self) -> str:
        return "rejected"


@pytest.fixture
def limitless(load):
    """A client whose API serves the fixture tournaments."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.removeprefix("/api")
        if path == "/tournaments":
            listed = [load(n, "details") for n in NAMES]
            return httpx2.Response(
                200, json=sorted(listed, key=lambda t: t["date"], reverse=True)
            )
        _, _, tid, kind = path.split("/")
        return httpx2.Response(200, json=load(tid.removeprefix("fixture-"), kind))

    return LimitlessClient(
        transport=httpx2.MockTransport(handler), min_interval=0, sleep=lambda s: None
    )


def run(limitless: LimitlessClient, catalog: FakeCatalog, species: SpeciesMap):
    return load_tournaments(
        limitless, catalog, species, format="M-C", since=SINCE, now=NOW
    )


def test_two_runs_give_the_same_counts(limitless, species: SpeciesMap) -> None:
    catalog = FakeCatalog()
    first = run(limitless, catalog, species)
    counts = catalog.counts()
    second = run(limitless, catalog, species)
    assert catalog.counts() == counts == (2, 9)
    assert (first.created, first.updated) == (2, 0)
    assert (second.created, second.updated) == (0, 2)
    assert first.matches == second.matches == 9
    assert first.excluded_pairings == {
        "tie": 1,
        "double_loss": 1,
        "no_opponent": 1,
        "bye": 1,
    }


def test_unfinished_tournaments_not_sent(limitless, species: SpeciesMap) -> None:
    catalog = FakeCatalog()
    summary = load_tournaments(
        limitless, catalog, species, format="M-C", since=SINCE, now=SINCE
    )
    assert (summary.seen, summary.unfinished) == (2, 2)
    assert catalog.tournaments == {}


def test_rejected_tournament_logged_and_skipped(limitless, species, caplog) -> None:
    with caplog.at_level(logging.ERROR):
        summary = run(limitless, FakeCatalog(grpc.StatusCode.INVALID_ARGUMENT), species)
    assert summary.failed == 2
    assert "catalog rejected tournament" in caplog.text


def test_unreachable_catalog_stops_the_run(limitless, species: SpeciesMap) -> None:
    with pytest.raises(grpc.RpcError):
        run(limitless, FakeCatalog(grpc.StatusCode.UNAVAILABLE), species)


def test_to_proto(load, species: SpeciesMap) -> None:
    tournament, _ = parse_tournament(
        load("swiss-bracket", "details"),
        load("swiss-bracket", "standings"),
        load("swiss-bracket", "pairings"),
        species,
        NOW,
    )
    message = to_proto(tournament)
    assert message.external_id == "fixture-swiss-bracket"
    assert message.date.ToDatetime(tzinfo=UTC) == tournament.date
    assert len(message.entries) == 15
    assert len(message.matches) == 5
    dropped = next(e for e in message.entries if not e.HasField("placing"))
    assert dropped.name.startswith("Player")
    member = message.entries[0].team[0]
    assert (member.species, member.item) == ("blastoise-mega", "Blastoisinite")
    assert not member.HasField("tera_type")
    assert list(member.moves) == [
        "Protect",
        "Shell Smash",
        "Water Spout",
        "Aura Sphere",
    ]


def test_refresh_analytics() -> None:
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append((request.method, request.url.path))
        return httpx2.Response(202)

    refresh_analytics("http://analytics:8000", transport=httpx2.MockTransport(handler))
    assert calls == [("POST", "/internal/refresh")]

    failing = httpx2.MockTransport(lambda r: httpx2.Response(500))
    with pytest.raises(httpx2.HTTPStatusError):
        refresh_analytics("http://analytics:8000", transport=failing)


def test_cli_rejects_bad_arguments(capsys) -> None:
    for argv in (
        [],
        ["tournaments", "--format", "M-C"],
        ["tournaments", "--format", "M-C", "--since", "12/09"],
    ):
        with pytest.raises(SystemExit) as info:
            main(argv)
        assert info.value.code == 2
