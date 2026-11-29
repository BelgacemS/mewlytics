import datetime

from google.protobuf import timestamp_pb2 as _timestamp_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class Source(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    SOURCE_UNSPECIFIED: _ClassVar[Source]
    SOURCE_LIMITLESS: _ClassVar[Source]
    SOURCE_USER: _ClassVar[Source]
SOURCE_UNSPECIFIED: Source
SOURCE_LIMITLESS: Source
SOURCE_USER: Source

class TeamMember(_message.Message):
    __slots__ = ("species", "item", "ability", "tera_type", "moves")
    SPECIES_FIELD_NUMBER: _ClassVar[int]
    ITEM_FIELD_NUMBER: _ClassVar[int]
    ABILITY_FIELD_NUMBER: _ClassVar[int]
    TERA_TYPE_FIELD_NUMBER: _ClassVar[int]
    MOVES_FIELD_NUMBER: _ClassVar[int]
    species: str
    item: str
    ability: str
    tera_type: str
    moves: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, species: _Optional[str] = ..., item: _Optional[str] = ..., ability: _Optional[str] = ..., tera_type: _Optional[str] = ..., moves: _Optional[_Iterable[str]] = ...) -> None: ...

class Entry(_message.Message):
    __slots__ = ("player", "name", "country", "placing", "wins", "losses", "ties", "team")
    PLAYER_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    COUNTRY_FIELD_NUMBER: _ClassVar[int]
    PLACING_FIELD_NUMBER: _ClassVar[int]
    WINS_FIELD_NUMBER: _ClassVar[int]
    LOSSES_FIELD_NUMBER: _ClassVar[int]
    TIES_FIELD_NUMBER: _ClassVar[int]
    TEAM_FIELD_NUMBER: _ClassVar[int]
    player: str
    name: str
    country: str
    placing: int
    wins: int
    losses: int
    ties: int
    team: _containers.RepeatedCompositeFieldContainer[TeamMember]
    def __init__(self, player: _Optional[str] = ..., name: _Optional[str] = ..., country: _Optional[str] = ..., placing: _Optional[int] = ..., wins: _Optional[int] = ..., losses: _Optional[int] = ..., ties: _Optional[int] = ..., team: _Optional[_Iterable[_Union[TeamMember, _Mapping]]] = ...) -> None: ...

class Match(_message.Message):
    __slots__ = ("phase", "round", "best_of", "player1", "player2", "winner")
    PHASE_FIELD_NUMBER: _ClassVar[int]
    ROUND_FIELD_NUMBER: _ClassVar[int]
    BEST_OF_FIELD_NUMBER: _ClassVar[int]
    PLAYER1_FIELD_NUMBER: _ClassVar[int]
    PLAYER2_FIELD_NUMBER: _ClassVar[int]
    WINNER_FIELD_NUMBER: _ClassVar[int]
    phase: int
    round: int
    best_of: int
    player1: str
    player2: str
    winner: str
    def __init__(self, phase: _Optional[int] = ..., round: _Optional[int] = ..., best_of: _Optional[int] = ..., player1: _Optional[str] = ..., player2: _Optional[str] = ..., winner: _Optional[str] = ...) -> None: ...

class Tournament(_message.Message):
    __slots__ = ("external_id", "name", "date", "format", "organizer", "player_count", "entries", "matches")
    EXTERNAL_ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    DATE_FIELD_NUMBER: _ClassVar[int]
    FORMAT_FIELD_NUMBER: _ClassVar[int]
    ORGANIZER_FIELD_NUMBER: _ClassVar[int]
    PLAYER_COUNT_FIELD_NUMBER: _ClassVar[int]
    ENTRIES_FIELD_NUMBER: _ClassVar[int]
    MATCHES_FIELD_NUMBER: _ClassVar[int]
    external_id: str
    name: str
    date: _timestamp_pb2.Timestamp
    format: str
    organizer: str
    player_count: int
    entries: _containers.RepeatedCompositeFieldContainer[Entry]
    matches: _containers.RepeatedCompositeFieldContainer[Match]
    def __init__(self, external_id: _Optional[str] = ..., name: _Optional[str] = ..., date: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., format: _Optional[str] = ..., organizer: _Optional[str] = ..., player_count: _Optional[int] = ..., entries: _Optional[_Iterable[_Union[Entry, _Mapping]]] = ..., matches: _Optional[_Iterable[_Union[Match, _Mapping]]] = ...) -> None: ...

class UpsertTournamentRequest(_message.Message):
    __slots__ = ("tournament",)
    TOURNAMENT_FIELD_NUMBER: _ClassVar[int]
    tournament: Tournament
    def __init__(self, tournament: _Optional[_Union[Tournament, _Mapping]] = ...) -> None: ...

class UpsertTournamentResponse(_message.Message):
    __slots__ = ("id", "created", "entries", "matches")
    ID_FIELD_NUMBER: _ClassVar[int]
    CREATED_FIELD_NUMBER: _ClassVar[int]
    ENTRIES_FIELD_NUMBER: _ClassVar[int]
    MATCHES_FIELD_NUMBER: _ClassVar[int]
    id: int
    created: bool
    entries: int
    matches: int
    def __init__(self, id: _Optional[int] = ..., created: _Optional[bool] = ..., entries: _Optional[int] = ..., matches: _Optional[int] = ...) -> None: ...

class Species(_message.Message):
    __slots__ = ("id", "name", "types")
    ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    TYPES_FIELD_NUMBER: _ClassVar[int]
    id: str
    name: str
    types: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, id: _Optional[str] = ..., name: _Optional[str] = ..., types: _Optional[_Iterable[str]] = ...) -> None: ...

class UpsertSpeciesRequest(_message.Message):
    __slots__ = ("species",)
    SPECIES_FIELD_NUMBER: _ClassVar[int]
    species: _containers.RepeatedCompositeFieldContainer[Species]
    def __init__(self, species: _Optional[_Iterable[_Union[Species, _Mapping]]] = ...) -> None: ...

class UpsertSpeciesResponse(_message.Message):
    __slots__ = ("upserted",)
    UPSERTED_FIELD_NUMBER: _ClassVar[int]
    upserted: int
    def __init__(self, upserted: _Optional[int] = ...) -> None: ...

class StreamRequest(_message.Message):
    __slots__ = ("until",)
    UNTIL_FIELD_NUMBER: _ClassVar[int]
    until: _timestamp_pb2.Timestamp
    def __init__(self, until: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ...) -> None: ...

class TournamentInfo(_message.Message):
    __slots__ = ("id", "date", "format", "source", "verified")
    ID_FIELD_NUMBER: _ClassVar[int]
    DATE_FIELD_NUMBER: _ClassVar[int]
    FORMAT_FIELD_NUMBER: _ClassVar[int]
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    VERIFIED_FIELD_NUMBER: _ClassVar[int]
    id: int
    date: _timestamp_pb2.Timestamp
    format: str
    source: Source
    verified: bool
    def __init__(self, id: _Optional[int] = ..., date: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., format: _Optional[str] = ..., source: _Optional[_Union[Source, str]] = ..., verified: _Optional[bool] = ...) -> None: ...

class TournamentEntry(_message.Message):
    __slots__ = ("tournament", "entry")
    TOURNAMENT_FIELD_NUMBER: _ClassVar[int]
    ENTRY_FIELD_NUMBER: _ClassVar[int]
    tournament: TournamentInfo
    entry: Entry
    def __init__(self, tournament: _Optional[_Union[TournamentInfo, _Mapping]] = ..., entry: _Optional[_Union[Entry, _Mapping]] = ...) -> None: ...

class TournamentMatch(_message.Message):
    __slots__ = ("tournament", "match")
    TOURNAMENT_FIELD_NUMBER: _ClassVar[int]
    MATCH_FIELD_NUMBER: _ClassVar[int]
    tournament: TournamentInfo
    match: Match
    def __init__(self, tournament: _Optional[_Union[TournamentInfo, _Mapping]] = ..., match: _Optional[_Union[Match, _Mapping]] = ...) -> None: ...
