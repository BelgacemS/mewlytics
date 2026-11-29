"""Load Limitless tournaments into catalog."""

import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

import grpc

from ingestion.client import LimitlessClient
from ingestion.convert import to_proto
from ingestion.parsing import parse_tournament
from ingestion.species import SpeciesMap
from mewlytics.v1 import catalog_pb2 as pb

log = logging.getLogger(__name__)


class CatalogWriter(Protocol):
    """The part of the generated CatalogStub used here."""

    def UpsertTournament(
        self, request: pb.UpsertTournamentRequest
    ) -> pb.UpsertTournamentResponse: ...


@dataclass
class Summary:
    seen: int = 0
    created: int = 0
    updated: int = 0
    unfinished: int = 0
    # Rejected by the parser or by catalog: logged, the others still load
    failed: int = 0
    matches: int = 0
    excluded_pairings: Counter[str] = field(default_factory=Counter)
    unmapped_stones: Counter[str] = field(default_factory=Counter)


def load_tournaments(
    client: LimitlessClient,
    catalog: CatalogWriter,
    species: SpeciesMap,
    *,
    format: str,
    since: datetime,
    now: datetime,
) -> Summary:
    """Fetch, parse and upsert every tournament of format scheduled since then.

    The upsert replaces a tournament as a whole, so running this twice gives
    the same data. A catalog that cannot be reached stops the run.
    """
    summary = Summary()
    for listed in client.tournaments(format=format, since=since):
        summary.seen += 1
        tid = listed["id"]
        details = client.details(tid)
        standings = client.standings(tid)
        pairings = client.pairings(tid)
        try:
            tournament, report = parse_tournament(
                details, standings, pairings, species, now
            )
        except (KeyError, TypeError, ValueError):
            log.exception("cannot parse tournament %s", tid)
            summary.failed += 1
            continue
        if tournament is None:
            log.info("skipped %s (%s): not finished", tid, listed["name"])
            summary.unfinished += 1
            continue
        try:
            response = catalog.UpsertTournament(
                pb.UpsertTournamentRequest(tournament=to_proto(tournament))
            )
        except grpc.RpcError as exc:
            if exc.code() != grpc.StatusCode.INVALID_ARGUMENT:
                raise
            log.error("catalog rejected tournament %s: %s", tid, exc.details())
            summary.failed += 1
            continue
        summary.created += response.created
        summary.updated += not response.created
        summary.matches += response.matches
        summary.excluded_pairings += report.excluded_pairings
        summary.unmapped_stones += report.unmapped_stones
        log.info(
            "%s %s (%s): %d entries, %d matches, excluded %s",
            "created" if response.created else "updated",
            tid,
            tournament.name,
            response.entries,
            response.matches,
            dict(report.excluded_pairings) or "none",
        )
    return summary
