"""Pure functions from Limitless responses to the records stored by catalog.

Field names follow https://docs.limitlesstcg.com/developer/tournaments. What
the docs leave out (team structure, bye encoding) was read on real responses,
see tests/fixtures.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ingestion.species import SpeciesMap, looks_like_mega_stone

Json = dict[str, Any]


@dataclass(frozen=True)
class TeamMember:
    species: str
    item: str | None
    ability: str | None
    tera_type: str | None
    moves: tuple[str, ...]


@dataclass(frozen=True)
class Entry:
    player: str
    name: str
    country: str | None
    # None for players who dropped
    placing: int | None
    wins: int | None
    losses: int | None
    ties: int | None
    team: tuple[TeamMember, ...]


@dataclass(frozen=True)
class Match:
    phase: int
    round: int
    best_of: int
    player1: str
    player2: str
    winner: str


@dataclass(frozen=True)
class Tournament:
    external_id: str
    name: str
    date: datetime
    format: str
    organizer: str | None
    player_count: int
    # Phases played in different modes (BO1 Swiss, BO3 top cut): the model
    # leaves these tournaments out as a whole (step 31)
    mixed_best_of: bool
    entries: tuple[Entry, ...]
    matches: tuple[Match, ...]


@dataclass
class Report:
    """What was left out, for the logs."""

    excluded_pairings: Counter[str] = field(default_factory=Counter)
    # "species + item" pairs that look like a mega stone missing from the map
    unmapped_stones: Counter[str] = field(default_factory=Counter)


def parse_date(value: str) -> datetime:
    """Limitless dates are ISO 8601 in UTC, e.g. 2026-11-27T23:00:00.000Z."""
    return datetime.fromisoformat(value)


def best_of_by_phase(details: Json) -> dict[int, int]:
    """Games per match in each phase, from its mode (BO1, BO3 or BO5)."""
    result = {}
    for phase in details["phases"]:
        mode = phase["mode"]
        if mode not in ("BO1", "BO3", "BO5"):
            raise ValueError(f"unknown mode {mode!r} in phase {phase['phase']}")
        result[phase["phase"]] = int(mode[2:])
    return result


def is_finished(
    date: datetime, standings: list[Json], pairings: list[Json], now: datetime
) -> bool:
    """Limitless has no status field: a finished tournament has started, has a
    winner in its standings and a result for every pairing."""
    return (
        date <= now
        and any(s.get("placing") == 1 for s in standings)
        and all(p.get("winner") is not None for p in pairings)
    )


def exclusion_reason(pairing: Json) -> str | None:
    """Why a pairing is not a decided match between two players, or None.

    winner is a player id, 0 for a tie and -1 for a double loss (documented).
    Without player2, the entry is a bye (winner = player1) or a loss for not
    showing up (winner = -1).
    """
    winner, player1, player2 = (
        pairing.get("winner"),
        pairing["player1"],
        pairing.get("player2"),
    )
    if winner is None:
        return "undecided"
    if not player2:
        return "bye" if winner == player1 else "no_opponent"
    if winner == 0:
        return "tie"
    if winner == -1:
        return "double_loss"
    if winner not in (player1, player2):
        return "invalid_winner"
    return None


def parse_team(
    decklist: list[Json] | None, species: SpeciesMap, report: Report
) -> tuple[TeamMember, ...]:
    team = []
    for member in decklist or []:
        limitless_id, item = member["id"], member.get("item") or None
        if looks_like_mega_stone(item) and not species.is_known_mega(
            limitless_id, item
        ):
            report.unmapped_stones[f"{limitless_id} + {item}"] += 1
        team.append(
            TeamMember(
                species=species.canonical(limitless_id, item),
                item=item,
                ability=member.get("ability") or None,
                tera_type=member.get("tera") or None,
                moves=tuple(member.get("attacks") or ()),
            )
        )
    return tuple(team)


def parse_entries(
    standings: list[Json], species: SpeciesMap, report: Report
) -> tuple[Entry, ...]:
    entries = []
    for s in standings:
        record = s.get("record") or {}
        entries.append(
            Entry(
                player=s["player"],
                name=s["name"],
                country=s.get("country") or None,
                placing=s.get("placing"),
                wins=record.get("wins"),
                losses=record.get("losses"),
                ties=record.get("ties"),
                team=parse_team(s.get("decklist"), species, report),
            )
        )
    return tuple(entries)


def parse_matches(
    pairings: list[Json], best_of: dict[int, int], players: set[str], report: Report
) -> tuple[Match, ...]:
    """Decided matches between two players of the standings.

    catalog does not check that the players of a match have an entry in the
    tournament, so a pairing with an unknown player is dropped here.
    """
    matches = []
    for p in pairings:
        reason = exclusion_reason(p)
        if reason is None and p["phase"] not in best_of:
            reason = "unknown_phase"
        if reason is None and not {p["player1"], p["player2"]} <= players:
            reason = "player_without_entry"
        if reason is not None:
            report.excluded_pairings[reason] += 1
            continue
        matches.append(
            Match(
                phase=p["phase"],
                round=p["round"],
                best_of=best_of[p["phase"]],
                player1=p["player1"],
                player2=p["player2"],
                winner=p["winner"],
            )
        )
    return tuple(matches)


def parse_tournament(
    details: Json,
    standings: list[Json],
    pairings: list[Json],
    species: SpeciesMap,
    now: datetime,
) -> tuple[Tournament | None, Report]:
    """The tournament to store, or None while it is not finished."""
    report = Report()
    date = parse_date(details["date"])
    if not is_finished(date, standings, pairings, now):
        return None, report
    best_of = best_of_by_phase(details)
    entries = parse_entries(standings, species, report)
    matches = parse_matches(pairings, best_of, {e.player for e in entries}, report)
    tournament = Tournament(
        external_id=details["id"],
        name=details["name"],
        date=date,
        format=details["format"],
        organizer=(details.get("organizer") or {}).get("name"),
        player_count=details["players"],
        mixed_best_of=len({m.best_of for m in matches}) > 1,
        entries=entries,
        matches=matches,
    )
    return tournament, report
