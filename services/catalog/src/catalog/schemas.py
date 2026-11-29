from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal, Self

from pydantic import (
    AliasPath,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Source = Literal["limitless", "user"]


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TournamentSummary(Schema):
    id: int
    name: str
    date: datetime
    format: str
    organizer: str | None
    player_count: int
    source: Source
    verified: bool


class TeamMemberOut(Schema):
    slot: int
    species: str
    item: str | None
    ability: str | None
    tera_type: str | None
    moves: list[str]


class EntryOut(Schema):
    # Limitless handle, null in tournaments entered by users
    player: str | None = Field(
        default=None, validation_alias=AliasPath("player", "handle")
    )
    name: str
    country: str | None
    placing: int | None
    wins: int | None
    losses: int | None
    ties: int | None
    team: list[TeamMemberOut]


class MatchOut(Schema):
    phase: int
    round: int
    best_of: int
    player1: str = Field(validation_alias=AliasPath("player1", "handle"))
    player2: str = Field(validation_alias=AliasPath("player2", "handle"))
    winner: str = Field(validation_alias=AliasPath("winner", "handle"))


class TournamentDetail(TournamentSummary):
    entries: list[EntryOut]
    matches: list[MatchOut]


# Tournaments entered by users

TEAM_SIZE = 6
MAX_ENTRIES = 16


Text16 = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)
]
Text64 = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
Text100 = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Text200 = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TeamMemberIn(Input):
    # Canonical id, mega forms included (e.g. raichu-mega-x). Checked against
    # the Pokémon reference once it exists (step 19).
    species: Annotated[
        str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64)
    ]
    item: Text64 | None = None
    ability: Text64 | None = None
    tera_type: Text16 | None = None
    moves: list[Text64] = Field(default_factory=list, max_length=4)


class EntryIn(Input):
    name: Text100
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None = None
    placing: int = Field(ge=1, le=MAX_ENTRIES)
    wins: int | None = Field(default=None, ge=0)
    losses: int | None = Field(default=None, ge=0)
    ties: int | None = Field(default=None, ge=0)
    # Empty, or the full team: partial teams would skew usage counts
    team: list[TeamMemberIn] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_team(self) -> Self:
        if len(self.team) not in (0, TEAM_SIZE):
            raise ValueError(f"a team has {TEAM_SIZE} Pokémon, or is left out")
        if len({m.species for m in self.team}) != len(self.team):
            raise ValueError("a team cannot hold the same species twice")
        return self


class TournamentIn(Input):
    """The winner with their team, or the standings down to the top 16."""

    name: Text200
    # Scheduled start, with its time zone
    date: AwareDatetime
    format: Literal["M-C"] = "M-C"
    organizer: Text200 | None = None
    player_count: int = Field(ge=2, le=10_000)
    entries: list[EntryIn] = Field(min_length=1, max_length=MAX_ENTRIES)

    @model_validator(mode="after")
    def check_standings(self) -> Self:
        # A day of slack for time zones ahead of UTC
        if self.date > datetime.now(UTC) + timedelta(days=1):
            raise ValueError("the tournament has not happened yet")
        winners = [e for e in self.entries if e.placing == 1]
        if len(winners) != 1:
            raise ValueError("exactly one entry must have placing 1")
        if not winners[0].team:
            raise ValueError("the winner's team is required")
        if len(self.entries) > self.player_count:
            raise ValueError("more entries than players")
        if max(e.placing for e in self.entries) > self.player_count:
            raise ValueError("a placing is beyond the number of players")
        return self
