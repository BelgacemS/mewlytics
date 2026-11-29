"""Command line of the ingestion jobs.

    python -m ingestion tournaments --format M-C --since 2026-09-12

Settings from the environment:
    CATALOG_ADDR   gRPC address of catalog (default catalog:50051, in the cluster)
    ANALYTICS_URL  if set, POST <ANALYTICS_URL>/internal/refresh after loading
"""

import argparse
import logging
import os
import sys
from datetime import UTC, date, datetime, time

import grpc
import httpx2

from ingestion.client import LimitlessClient
from ingestion.species import SpeciesMap
from ingestion.tournaments import Summary, load_tournaments
from mewlytics.v1 import catalog_pb2_grpc

log = logging.getLogger("ingestion")


def refresh_analytics(
    base_url: str, transport: httpx2.BaseTransport | None = None
) -> None:
    """Ask analytics to recompute. Raises on failure, which fails the job: safe,
    since running the job again only repeats idempotent upserts."""
    with httpx2.Client(base_url=base_url, timeout=30.0, transport=transport) as http:
        http.post("/internal/refresh").raise_for_status()


def _since(value: str) -> datetime:
    """A day, taken from midnight UTC."""
    return datetime.combine(date.fromisoformat(value), time(), tzinfo=UTC)


def _log_summary(summary: Summary) -> None:
    log.info(
        "tournaments: %d seen, %d created, %d updated, %d not finished, %d failed; %d matches",
        summary.seen,
        summary.created,
        summary.updated,
        summary.unfinished,
        summary.failed,
        summary.matches,
    )
    log.info("excluded pairings: %s", dict(summary.excluded_pairings) or "none")
    if summary.unmapped_stones:
        log.warning(
            "mega stones missing from species_map.csv: %s",
            dict(summary.unmapped_stones),
        )


def tournaments(args: argparse.Namespace) -> int:
    species = SpeciesMap.load()
    address = os.environ.get("CATALOG_ADDR", "catalog:50051")
    with (
        LimitlessClient() as client,
        grpc.insecure_channel(address) as channel,
    ):
        summary = load_tournaments(
            client,
            catalog_pb2_grpc.CatalogStub(channel),
            species,
            format=args.format,
            since=args.since,
            now=datetime.now(UTC),
        )
    _log_summary(summary)
    if analytics := os.environ.get("ANALYTICS_URL"):
        try:
            refresh_analytics(analytics)
        except httpx2.HTTPError:
            log.exception("analytics refresh failed")
            return 1
        log.info("analytics refresh requested")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ingestion")
    commands = parser.add_subparsers(required=True)
    load = commands.add_parser(
        "tournaments", help="load Limitless tournaments into catalog"
    )
    load.add_argument("--format", required=True, help="Limitless format id, e.g. M-C")
    load.add_argument(
        "--since", required=True, type=_since, help="first day, YYYY-MM-DD"
    )
    load.set_defaults(run=tournaments)
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    # One line per request would flood the log of a full load (about 1900 requests)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
