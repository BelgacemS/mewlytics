"""Parsed tournaments to the messages of the catalog gRPC API."""

from google.protobuf.timestamp_pb2 import Timestamp

from ingestion.parsing import Entry, Match, TeamMember, Tournament
from mewlytics.v1 import catalog_pb2 as pb


def _team_member(m: TeamMember) -> pb.TeamMember:
    # None leaves an optional field unset
    return pb.TeamMember(
        species=m.species,
        item=m.item,
        ability=m.ability,
        tera_type=m.tera_type,
        moves=m.moves,
    )


def _entry(e: Entry) -> pb.Entry:
    return pb.Entry(
        player=e.player,
        name=e.name,
        country=e.country,
        placing=e.placing,
        wins=e.wins,
        losses=e.losses,
        ties=e.ties,
        team=[_team_member(m) for m in e.team],
    )


def _match(m: Match) -> pb.Match:
    return pb.Match(
        phase=m.phase,
        round=m.round,
        best_of=m.best_of,
        player1=m.player1,
        player2=m.player2,
        winner=m.winner,
    )


def to_proto(t: Tournament) -> pb.Tournament:
    date = Timestamp()
    date.FromDatetime(t.date)
    return pb.Tournament(
        external_id=t.external_id,
        name=t.name,
        date=date,
        format=t.format,
        organizer=t.organizer,
        player_count=t.player_count,
        entries=[_entry(e) for e in t.entries],
        matches=[_match(m) for m in t.matches],
    )
