import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, status
from sqlalchemy import Select, select
from sqlalchemy.orm import selectinload

from catalog.db import init_db, session_scope
from catalog.grpc_service import create_server
from catalog.models import Entry, Match, TeamMember, Tournament
from catalog.schemas import (
    Source,
    TournamentDetail,
    TournamentIn,
    TournamentSummary,
)
from catalog.security import TokenVerifier, User, current_user

# Endpoints are plain `def`: FastAPI runs them in its threadpool, and the ORM
# objects are converted to schemas inside the session, never after it closes.

router = APIRouter(prefix="/api/catalog")
me_router = APIRouter(prefix="/api/catalog/me")

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def _summaries(
    stmt: Select[tuple[Tournament]], limit: int, offset: int
) -> list[TournamentSummary]:
    stmt = (
        stmt.order_by(Tournament.date.desc(), Tournament.id.desc())
        .limit(limit)
        .offset(offset)
    )
    with session_scope() as session:
        return [TournamentSummary.model_validate(t) for t in session.scalars(stmt)]


@router.get("/tournaments")
def list_tournaments(
    limit: Limit = 50, offset: Offset = 0, source: Source | None = None
) -> list[TournamentSummary]:
    """Tournaments, most recent first, from Limitless and entered by users."""
    stmt = select(Tournament)
    if source is not None:
        stmt = stmt.where(Tournament.source == source)
    return _summaries(stmt, limit, offset)


@router.get("/tournaments/{tournament_id}")
def get_tournament(tournament_id: int) -> TournamentDetail:
    """A tournament with its standings, teams and matches."""
    stmt = (
        select(Tournament)
        .where(Tournament.id == tournament_id)
        .options(
            selectinload(Tournament.entries).options(
                selectinload(Entry.player), selectinload(Entry.team)
            ),
            selectinload(Tournament.matches).options(
                selectinload(Match.player1),
                selectinload(Match.player2),
                selectinload(Match.winner),
            ),
        )
    )
    with session_scope() as session:
        tournament = session.scalar(stmt)
        if tournament is None:
            raise HTTPException(status_code=404, detail="Tournament not found")
        return TournamentDetail.model_validate(tournament)


@me_router.post("/tournaments", status_code=status.HTTP_201_CREATED)
def create_my_tournament(
    body: TournamentIn, user: Annotated[User, Depends(current_user)]
) -> TournamentDetail:
    """Enter a local tournament. It stays unverified."""
    tournament = Tournament(
        name=body.name,
        # In UTC, as read back from the database
        date=body.date.astimezone(UTC),
        format=body.format,
        organizer=body.organizer,
        player_count=body.player_count,
        source="user",
        verified=False,
        submitted_by=user.id,
        # Sorted here because the response is built from these objects, not
        # reloaded with the ordering of the relationship
        entries=[
            Entry(
                name=e.name,
                country=e.country,
                placing=e.placing,
                wins=e.wins,
                losses=e.losses,
                ties=e.ties,
                team=[
                    TeamMember(slot=slot, **m.model_dump())
                    for slot, m in enumerate(e.team, start=1)
                ],
            )
            for e in sorted(body.entries, key=lambda e: e.placing)
        ],
    )
    with session_scope() as session:
        session.add(tournament)
        session.flush()
        return TournamentDetail.model_validate(tournament)


@me_router.get("/tournaments")
def list_my_tournaments(
    user: Annotated[User, Depends(current_user)],
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[TournamentSummary]:
    """Tournaments entered by the current user, most recent first."""
    stmt = select(Tournament).where(Tournament.submitted_by == user.id)
    return _summaries(stmt, limit, offset)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.verifier = TokenVerifier.from_env()
    init_db()
    # start() returns at once: the server runs on its own threads, and
    # wait_for_termination() would block the event loop
    server, app.state.grpc_port = create_server(
        f"[::]:{os.environ.get('GRPC_PORT', '50051')}"
    )
    server.start()
    yield
    server.stop(grace=5).wait()


app = FastAPI(
    title="catalog",
    lifespan=lifespan,
    # Under the prefix routed by the gateway
    docs_url="/api/catalog/docs",
    openapi_url="/api/catalog/openapi.json",
    redoc_url=None,
)
app.include_router(router)
app.include_router(me_router)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}
