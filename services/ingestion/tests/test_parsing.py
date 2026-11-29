import copy
from datetime import UTC, datetime
from typing import Any

import pytest

from ingestion.parsing import (
    Report,
    Tournament,
    best_of_by_phase,
    exclusion_reason,
    parse_date,
    parse_team,
    parse_tournament,
)
from ingestion.species import SpeciesMap

LATER = datetime(2027, 1, 1, tzinfo=UTC)


@pytest.fixture
def parse(load, species: SpeciesMap):
    """Parse a fixture tournament, with some responses replaced if given."""

    def run(
        name: str, now: datetime = LATER, **changes: Any
    ) -> tuple[Tournament | None, Report]:
        responses = {k: load(name, k) for k in ("details", "standings", "pairings")}
        responses.update(changes)
        return parse_tournament(
            responses["details"],
            responses["standings"],
            responses["pairings"],
            species,
            now,
        )

    return run


def test_parse_date_is_utc() -> None:
    assert parse_date("2026-11-27T23:00:00.000Z") == datetime(
        2026, 11, 27, 23, tzinfo=UTC
    )


def test_every_exclusion_rule(parse) -> None:
    tournament, report = parse("swiss-bracket")
    assert report.excluded_pairings == {
        "tie": 1,
        "double_loss": 1,
        "no_opponent": 1,
        "bye": 1,
    }
    assert len(tournament.matches) == 5
    assert all(m.winner in (m.player1, m.player2) for m in tournament.matches)


@pytest.mark.parametrize(
    "index, reason",
    [(0, "no_opponent"), (1, None), (4, "double_loss"), (5, "tie"), (8, "bye")],
    ids=[
        "winner -1 without opponent",
        "decided",
        "double loss",
        "tie",
        "bye in top cut",
    ],
)
def test_exclusion_reason_on_real_pairings(
    load, index: int, reason: str | None
) -> None:
    assert exclusion_reason(load("swiss-bracket", "pairings")[index]) == reason


def test_exclusion_reason_edge_cases() -> None:
    base = {"phase": 1, "round": 1, "player1": "a", "player2": "b"}
    assert exclusion_reason(base | {"winner": None}) == "undecided"
    assert exclusion_reason(base | {"winner": "c"}) == "invalid_winner"
    assert exclusion_reason(base | {"player2": "", "winner": "a"}) == "bye"


def test_mode_per_phase(load, parse) -> None:
    assert best_of_by_phase(load("swiss-bracket", "details")) == {1: 3, 2: 3}
    assert best_of_by_phase(load("mixed-modes", "details")) == {1: 1, 2: 3}
    tournament, _ = parse("mixed-modes")
    assert [(m.phase, m.best_of) for m in tournament.matches] == [
        (1, 1),
        (1, 1),
        (2, 3),
        (2, 3),
    ]


def test_unknown_mode_rejected(load) -> None:
    details = load("swiss-bracket", "details")
    details["phases"][0]["mode"] = "BO2"
    with pytest.raises(ValueError, match="BO2"):
        best_of_by_phase(details)


def test_mixed_tournaments_marked(parse) -> None:
    assert parse("mixed-modes")[0].mixed_best_of
    assert not parse("swiss-bracket")[0].mixed_best_of


def test_pairing_in_unknown_phase_excluded(load, parse) -> None:
    pairings = load("swiss-bracket", "pairings")
    pairings[1]["phase"] = 3
    tournament, report = parse("swiss-bracket", pairings=pairings)
    assert report.excluded_pairings["unknown_phase"] == 1
    assert len(tournament.matches) == 4


def test_tournament_fields(parse) -> None:
    tournament, _ = parse("swiss-bracket")
    assert tournament.external_id == "fixture-swiss-bracket"
    assert tournament.format == "M-C"
    assert tournament.date.tzinfo is not None
    assert tournament.organizer == "Some organizer"
    assert tournament.player_count == 55


def test_entries(parse) -> None:
    tournament, _ = parse("swiss-bracket")
    assert len(tournament.entries) == 15
    winner = next(e for e in tournament.entries if e.placing == 1)
    assert len(winner.team) == 6
    # Dropped players have no placing
    assert any(e.placing is None for e in tournament.entries)
    first = tournament.entries[0]
    assert (first.player, first.name, first.country) == ("player-01", "Player 01", "IN")
    assert first.team[0].species == "blastoise-mega"
    assert first.team[0].item == "Blastoisinite"
    assert first.team[0].moves == (
        "Protect",
        "Shell Smash",
        "Water Spout",
        "Aura Sphere",
    )
    assert first.team[0].tera_type is None


@pytest.mark.parametrize(
    "change", ["future date", "no winner in standings", "pairing without result"]
)
def test_unfinished_tournament_skipped(load, species: SpeciesMap, change: str) -> None:
    # Derived from the real fixture: Limitless has no status field
    details = load("swiss-bracket", "details")
    standings = load("swiss-bracket", "standings")
    pairings = load("swiss-bracket", "pairings")
    now = LATER
    if change == "future date":
        now = parse_date(details["date"])
        details["date"] = "2027-02-01T10:00:00.000Z"
    elif change == "no winner in standings":
        for s in standings:
            s["placing"] = None
    else:
        pairings[1]["winner"] = None
    tournament, report = parse_tournament(details, standings, pairings, species, now)
    assert tournament is None
    assert report == Report()


def test_unmapped_mega_stone_reported(load, species: SpeciesMap) -> None:
    decklist = copy.deepcopy(load("swiss-bracket", "standings")[0]["decklist"])
    decklist[1] |= {"id": "fakemon", "item": "Fakemonite"}
    report = Report()
    team = parse_team(decklist, species, report)
    assert team[1].species == "fakemon"
    assert report.unmapped_stones == {"fakemon + Fakemonite": 1}


def test_match_with_player_without_entry_dropped(load, parse) -> None:
    pairings = load("swiss-bracket", "pairings")
    pairings[1]["player2"] = "not-in-standings"
    tournament, report = parse("swiss-bracket", pairings=pairings)
    assert report.excluded_pairings["player_without_entry"] == 1
    assert len(tournament.matches) == 4
    handles = {e.player for e in tournament.entries}
    assert all({m.player1, m.player2} <= handles for m in tournament.matches)
