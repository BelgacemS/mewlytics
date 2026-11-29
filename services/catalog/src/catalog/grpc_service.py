"""gRPC API of catalog, for ingestion (writes) and analytics (reads).

It runs in the FastAPI process, on its own port and thread pool. The port is
plaintext: in the cluster, the Istio sidecar adds mTLS.
"""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC

import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from catalog.db import session_scope
from catalog.models import Entry, Match, Player, TeamMember, Tournament
from mewlytics.v1 import catalog_pb2 as pb
from mewlytics.v1 import catalog_pb2_grpc

# Streams read the database in batches, each in its own session: holding the
# global SQLite lock for a whole stream would block every REST request for as
# long as the client takes to read it.
STREAM_BATCH_SIZE = 500

_SOURCES = {"limitless": pb.SOURCE_LIMITLESS, "user": pb.SOURCE_USER}


# Conversions


def _timestamp(value) -> Timestamp:
    ts = Timestamp()
    ts.FromDatetime(value)
    return ts


def _optional(msg, field: str):
    return getattr(msg, field) if msg.HasField(field) else None


def _team_member_from_proto(slot: int, m: pb.TeamMember) -> TeamMember:
    return TeamMember(
        slot=slot,
        species=m.species,
        item=_optional(m, "item"),
        ability=_optional(m, "ability"),
        tera_type=_optional(m, "tera_type"),
        moves=list(m.moves),
    )


def _entry_from_proto(e: pb.Entry, players: dict[str, Player]) -> Entry:
    return Entry(
        player=players[e.player],
        name=e.name,
        country=_optional(e, "country"),
        placing=_optional(e, "placing"),
        wins=_optional(e, "wins"),
        losses=_optional(e, "losses"),
        ties=_optional(e, "ties"),
        team=[_team_member_from_proto(i, m) for i, m in enumerate(e.team, start=1)],
    )


def _match_from_proto(m: pb.Match, players: dict[str, Player]) -> Match:
    return Match(
        phase=m.phase,
        round=m.round,
        best_of=m.best_of,
        player1=players[m.player1],
        player2=players[m.player2],
        winner=players[m.winner],
    )


def _tournament_info(t: Tournament) -> pb.TournamentInfo:
    return pb.TournamentInfo(
        id=t.id,
        date=_timestamp(t.date),
        format=t.format,
        source=_SOURCES[t.source],
        verified=t.verified,
    )


def _entry_to_proto(e: Entry) -> pb.TournamentEntry:
    team = [
        pb.TeamMember(
            species=m.species,
            item=m.item,
            ability=m.ability,
            tera_type=m.tera_type,
            moves=m.moves,
        )
        for m in e.team
    ]
    entry = pb.Entry(
        player=e.player.handle if e.player else None,
        name=e.name,
        country=e.country,
        placing=e.placing,
        wins=e.wins,
        losses=e.losses,
        ties=e.ties,
        team=team,
    )
    return pb.TournamentEntry(tournament=_tournament_info(e.tournament), entry=entry)


def _match_to_proto(m: Match) -> pb.TournamentMatch:
    match = pb.Match(
        phase=m.phase,
        round=m.round,
        best_of=m.best_of,
        player1=m.player1.handle,
        player2=m.player2.handle,
        winner=m.winner.handle,
    )
    return pb.TournamentMatch(tournament=_tournament_info(m.tournament), match=match)


def _check_tournament(t: pb.Tournament) -> str | None:
    """Why the tournament cannot be stored, or None."""
    if not t.external_id:
        return "external_id is required"
    if not t.HasField("date"):
        return "date is required"
    handles = [e.player for e in t.entries]
    if not all(handles):
        return "every entry of a Limitless tournament needs a player"
    if len(set(handles)) != len(handles):
        return "a player has two entries"
    if any(len(e.team) > 6 for e in t.entries):
        return "a team has more than 6 members"
    for m in t.matches:
        if not (m.player1 and m.player2) or m.player1 == m.player2:
            return "a match needs two different players"
        if m.winner not in (m.player1, m.player2):
            return "the winner of a match must be one of its players"
    return None


# Reads


def _stream[R: (Entry, Match), M](
    stmt: Select[tuple[R]],
    model: type[R],
    to_proto: Callable[[R], M],
    batch_size: int,
) -> Iterator[M]:
    """Yield the converted rows of stmt, read in id order, one batch per session."""
    last_id = 0
    while True:
        with session_scope() as session:
            rows = session.scalars(
                stmt.where(model.id > last_id).order_by(model.id).limit(batch_size)
            ).all()
            if not rows:
                return
            last_id = rows[-1].id
            batch = [to_proto(row) for row in rows]
        # Yielded outside the session, so the lock is free while the client reads
        yield from batch


def _until(request: pb.StreamRequest):
    if request.HasField("until"):
        return Tournament.date < request.until.ToDatetime(tzinfo=UTC)
    return None


class CatalogService(catalog_pb2_grpc.CatalogServicer):
    def __init__(self, batch_size: int = STREAM_BATCH_SIZE) -> None:
        self._batch_size = batch_size

    def UpsertTournament(
        self, request: pb.UpsertTournamentRequest, context: grpc.ServicerContext
    ) -> pb.UpsertTournamentResponse:
        t = request.tournament
        problem = _check_tournament(t)
        if problem is not None:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, problem)
        try:
            return self._upsert(t)
        except IntegrityError as exc:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc.orig))

    def _upsert(self, t: pb.Tournament) -> pb.UpsertTournamentResponse:
        handles = {e.player for e in t.entries}
        handles |= {h for m in t.matches for h in (m.player1, m.player2)}
        with session_scope() as session:
            players = {
                p.handle: p
                for p in session.scalars(
                    select(Player).where(Player.handle.in_(handles))
                )
            }
            for handle in handles - players.keys():
                players[handle] = Player(handle=handle)
                session.add(players[handle])

            tournament = session.scalar(
                select(Tournament).where(Tournament.external_id == t.external_id)
            )
            created = tournament is None
            if created:
                tournament = Tournament(
                    external_id=t.external_id, source="limitless", verified=True
                )
                session.add(tournament)
            else:
                # Old rows first: the unit of work inserts before it deletes,
                # which would break the (tournament, player) unique constraint
                tournament.entries.clear()
                tournament.matches.clear()
                session.flush()

            tournament.name = t.name
            tournament.date = t.date.ToDatetime(tzinfo=UTC)
            tournament.format = t.format
            tournament.organizer = _optional(t, "organizer")
            tournament.player_count = t.player_count
            tournament.entries = [_entry_from_proto(e, players) for e in t.entries]
            tournament.matches = [_match_from_proto(m, players) for m in t.matches]
            session.flush()
            return pb.UpsertTournamentResponse(
                id=tournament.id,
                created=created,
                entries=len(t.entries),
                matches=len(t.matches),
            )

    def StreamEntries(
        self, request: pb.StreamRequest, context: grpc.ServicerContext
    ) -> Iterator[pb.TournamentEntry]:
        stmt = (
            select(Entry)
            .join(Entry.tournament)
            .options(
                joinedload(Entry.tournament),
                joinedload(Entry.player),
                selectinload(Entry.team),
            )
        )
        if (cond := _until(request)) is not None:
            stmt = stmt.where(cond)
        yield from _stream(stmt, Entry, _entry_to_proto, self._batch_size)

    def StreamMatches(
        self, request: pb.StreamRequest, context: grpc.ServicerContext
    ) -> Iterator[pb.TournamentMatch]:
        stmt = (
            select(Match)
            .join(Match.tournament)
            .options(
                joinedload(Match.tournament),
                joinedload(Match.player1),
                joinedload(Match.player2),
                joinedload(Match.winner),
            )
        )
        if (cond := _until(request)) is not None:
            stmt = stmt.where(cond)
        yield from _stream(stmt, Match, _match_to_proto, self._batch_size)


def create_server(
    address: str, service: CatalogService | None = None, max_workers: int = 8
) -> tuple[grpc.Server, int]:
    """A server bound to address (port 0 picks a free one), not started yet.

    Each running call holds a worker, streams included.
    """
    server = grpc.server(ThreadPoolExecutor(max_workers=max_workers))
    catalog_pb2_grpc.add_CatalogServicer_to_server(service or CatalogService(), server)
    port = server.add_insecure_port(address)
    return server, port
