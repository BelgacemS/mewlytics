from collections.abc import Iterator
from datetime import UTC, datetime

import grpc
import pytest
from fastapi.testclient import TestClient
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy import func, select

from catalog.db import _lock, session_scope
from catalog.grpc_service import CatalogService, _stream, create_server
from catalog.main import app
from catalog.models import Entry, Player, Tournament
from mewlytics.v1 import catalog_pb2 as pb
from mewlytics.v1 import catalog_pb2_grpc

Stub = catalog_pb2_grpc.CatalogStub


@pytest.fixture
def stub(tables: None) -> Iterator[Stub]:
    # Batches of 2 rows, so that three entries take two batches
    server, port = create_server("127.0.0.1:0", CatalogService(batch_size=2))
    server.start()
    with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
        yield catalog_pb2_grpc.CatalogStub(channel)
    server.stop(None).wait()


def ts(*args: int) -> Timestamp:
    t = Timestamp()
    t.FromDatetime(datetime(*args, tzinfo=UTC))
    return t


def team(prefix: str) -> list[pb.TeamMember]:
    return [pb.TeamMember(species=f"{prefix}-{i}") for i in range(1, 7)]


def make_tournament(external_id: str = "lt-1", day: int = 20) -> pb.Tournament:
    return pb.Tournament(
        external_id=external_id,
        name="Regional",
        date=ts(2026, 9, day, 9),
        format="M-C",
        organizer="Some league",
        player_count=3,
        entries=[
            pb.Entry(
                player="alice",
                name="Alice",
                country="FR",
                placing=1,
                wins=2,
                losses=0,
                ties=0,
                team=[
                    pb.TeamMember(
                        species="raichu-mega-x",
                        item="Raichunite X",
                        ability="Lightning Rod",
                        tera_type="Water",
                        moves=["Fake Out", "Protect"],
                    ),
                    *team("a")[1:],
                ],
            ),
            # No country nor record: they must come back unset, not empty or 0
            pb.Entry(player="bob", name="Bob", placing=2, team=team("b")),
            pb.Entry(player="carol", name="Carol"),
        ],
        matches=[
            pb.Match(
                phase=1,
                round=1,
                best_of=3,
                player1="carol",
                player2="alice",
                winner="alice",
            ),
            pb.Match(
                phase=1,
                round=2,
                best_of=3,
                player1="bob",
                player2="carol",
                winner="bob",
            ),
            pb.Match(
                phase=2,
                round=1,
                best_of=3,
                player1="alice",
                player2="bob",
                winner="alice",
            ),
        ],
    )


def upsert(stub: Stub, tournament: pb.Tournament) -> pb.UpsertTournamentResponse:
    return stub.UpsertTournament(pb.UpsertTournamentRequest(tournament=tournament))


def entries(stub: Stub, **request) -> list[pb.TournamentEntry]:
    return list(stub.StreamEntries(pb.StreamRequest(**request)))


def matches(stub: Stub, **request) -> list[pb.TournamentMatch]:
    return list(stub.StreamMatches(pb.StreamRequest(**request)))


def test_upsert_then_stream_returns_sent_data(stub: Stub) -> None:
    sent = make_tournament()
    response = upsert(stub, sent)
    assert (response.created, response.entries, response.matches) == (True, 3, 3)

    streamed = entries(stub)
    assert [e.entry for e in streamed] == list(sent.entries)
    assert not streamed[1].entry.HasField("country")
    assert not streamed[1].entry.HasField("wins")
    assert [m.match for m in matches(stub)] == list(sent.matches)

    info = streamed[0].tournament
    assert info == pb.TournamentInfo(
        id=response.id,
        date=sent.date,
        format="M-C",
        source=pb.SOURCE_LIMITLESS,
        verified=True,
    )


def test_upsert_is_idempotent(stub: Stub) -> None:
    first = upsert(stub, make_tournament())
    second = upsert(stub, make_tournament())
    assert (first.created, second.created) == (True, False)
    assert first.id == second.id
    assert (len(entries(stub)), len(matches(stub))) == (3, 3)


def test_upsert_replaces_entries_and_matches(stub: Stub) -> None:
    upsert(stub, make_tournament())
    changed = make_tournament()
    changed.name = "Regional (corrected)"
    del changed.entries[2]
    changed.entries[1].placing = 3
    del changed.matches[:2]
    upsert(stub, changed)

    assert [e.entry for e in entries(stub)] == list(changed.entries)
    assert [m.match for m in matches(stub)] == list(changed.matches)
    with session_scope() as session:
        assert session.scalars(select(Tournament.name)).all() == [
            "Regional (corrected)"
        ]


def test_players_shared_across_tournaments(stub: Stub) -> None:
    upsert(stub, make_tournament("lt-1", day=13))
    upsert(stub, make_tournament("lt-2", day=20))
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(Player)) == 3
    assert {e.tournament.id for e in entries(stub)} == {1, 2}


def without(field: str) -> pb.Tournament:
    t = make_tournament()
    t.ClearField(field)
    return t


def with_entry(**changes) -> pb.Tournament:
    t = make_tournament()
    for name, value in changes.items():
        setattr(t.entries[1], name, value)
    return t


def with_match(**changes) -> pb.Tournament:
    t = make_tournament()
    for name, value in changes.items():
        setattr(t.matches[0], name, value)
    return t


def with_big_team() -> pb.Tournament:
    t = make_tournament()
    t.entries[0].team.append(pb.TeamMember(species="extra"))
    return t


@pytest.mark.parametrize(
    "tournament",
    [
        without("external_id"),
        without("date"),
        with_entry(player=""),
        with_entry(player="alice"),
        with_big_team(),
        with_match(winner="bob"),
        with_match(player1="alice"),
    ],
    ids=[
        "no external id",
        "no date",
        "entry without player",
        "two entries of one player",
        "team of 7",
        "winner not in the match",
        "player against themself",
    ],
)
def test_upsert_rejects_invalid(stub: Stub, tournament: pb.Tournament) -> None:
    with pytest.raises(grpc.RpcError) as info:
        upsert(stub, tournament)
    assert info.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    assert entries(stub) == []


def test_stream_until(stub: Stub) -> None:
    upsert(stub, make_tournament("lt-1", day=13))
    upsert(stub, make_tournament("lt-2", day=20))
    early = entries(stub, until=ts(2026, 9, 20, 9))
    assert {e.tournament.date.ToDatetime().day for e in early} == {13}
    assert len(matches(stub, until=ts(2026, 9, 20, 9))) == 3
    assert len(entries(stub, until=ts(2026, 9, 21))) == 6


def test_stream_user_tournament(stub: Stub) -> None:
    with session_scope() as session:
        session.add(
            Tournament(
                name="Local",
                date=datetime(2026, 9, 20, tzinfo=UTC),
                format="M-C",
                organizer=None,
                player_count=8,
                source="user",
                verified=False,
                submitted_by="1",
                entries=[Entry(name="Paul", country=None, placing=1)],
            )
        )
    (streamed,) = entries(stub)
    assert (streamed.tournament.source, streamed.tournament.verified) == (
        pb.SOURCE_USER,
        False,
    )
    assert not streamed.entry.HasField("player")
    assert streamed.entry.name == "Paul"


def test_stream_releases_the_lock_between_batches(stub: Stub) -> None:
    upsert(stub, make_tournament())
    rows = _stream(select(Entry), Entry, lambda e: e.name, batch_size=2)
    assert next(rows) == "Alice"
    # Paused inside the first batch, the lock must be free for REST requests
    assert not _lock.locked()
    assert list(rows) == ["Bob", "Carol"]


def test_upsert_species_not_implemented_yet(stub: Stub) -> None:
    with pytest.raises(grpc.RpcError) as info:
        stub.UpsertSpecies(pb.UpsertSpeciesRequest())
    assert info.value.code() == grpc.StatusCode.UNIMPLEMENTED


def test_lifespan_runs_the_grpc_server(tables: None) -> None:
    with TestClient(app):
        port = app.state.grpc_port
        assert port > 0
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            assert entries(catalog_pb2_grpc.CatalogStub(channel)) == []
    with (
        grpc.insecure_channel(f"127.0.0.1:{port}") as channel,
        pytest.raises(grpc.RpcError) as info,
    ):
        entries(catalog_pb2_grpc.CatalogStub(channel))
    assert info.value.code() == grpc.StatusCode.UNAVAILABLE
