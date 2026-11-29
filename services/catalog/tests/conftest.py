import json
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Self

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm

from catalog.db import engine, init_db, session_scope
from catalog.main import app
from catalog.models import Base, Entry, Match, Player, TeamMember, Tournament


@pytest.fixture(autouse=True)
def free_grpc_port(monkeypatch: pytest.MonkeyPatch) -> None:
    # The app starts its gRPC server in the lifespan: never on the real port
    monkeypatch.setenv("GRPC_PORT", "0")


@pytest.fixture
def tables() -> Iterator[None]:
    init_db()
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def client(tables: None) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


@pytest.fixture
def tournament_id(tables: None) -> int:
    """One tournament with three players, alice's full team and three matches.

    Rows are inserted out of order to check the ordering done by the API.
    """
    with session_scope() as session:
        alice, bob, carol = (Player(handle=h) for h in ("alice", "bob", "carol"))
        t = Tournament(
            external_id="limitless-1",
            name="Regional",
            date=datetime(2026, 9, 20, 9, 0, tzinfo=UTC),
            format="M-C",
            organizer="Some league",
            player_count=3,
        )
        t.entries = [
            Entry(player=carol, name="Carol", country=None, placing=None, losses=2),
            Entry(player=bob, name="Bob", country="DE", placing=2, wins=1, losses=1),
            Entry(
                player=alice,
                name="Alice",
                country="FR",
                placing=1,
                wins=2,
                team=[
                    TeamMember(slot=s, species=f"species-{s}", moves=["protect"])
                    for s in (6, 5, 4, 3, 2, 1)
                ],
            ),
        ]
        t.matches = [
            Match(
                phase=2, round=1, best_of=3, player1=alice, player2=bob, winner=alice
            ),
            Match(phase=1, round=2, best_of=3, player1=bob, player2=carol, winner=bob),
            Match(
                phase=1, round=1, best_of=3, player1=carol, player2=alice, winner=alice
            ),
        ]
        session.add(t)
        session.flush()
        return t.id


# Access tokens, as issued by auth

ISSUER = "test-issuer"
KID = "test-key"


@pytest.fixture(scope="session")
def signing_key() -> RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def other_key() -> RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class JwksServer:
    """Serves a fixed JWKS over HTTP and counts the requests it gets."""

    def __init__(self, jwks: dict) -> None:
        body = json.dumps(jwks).encode()
        self.requests = 0
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                server.requests += 1
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._httpd.server_port}/jwks.json"
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, kwargs={"poll_interval": 0.05}
        )

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join()


@pytest.fixture
def jwks_server(signing_key: RSAPrivateKey) -> Iterator[JwksServer]:
    jwk = RSAAlgorithm.to_jwk(signing_key.public_key(), as_dict=True)
    jwk |= {"kid": KID, "use": "sig", "alg": "RS256"}
    with JwksServer({"keys": [jwk]}) as server:
        yield server


@pytest.fixture
def auth_client(
    tables: None, jwks_server: JwksServer, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """A client of an app that checks tokens against jwks_server."""
    monkeypatch.setenv("AUTH_JWKS_URL", jwks_server.url)
    monkeypatch.setenv("AUTH_ISSUER", ISSUER)
    with TestClient(app) as client:
        yield client


MakeToken = Callable[..., str]


@pytest.fixture
def make_token(signing_key: RSAPrivateKey) -> MakeToken:
    def make(
        sub: str = "1",
        key: RSAPrivateKey | None = None,
        issuer: str = ISSUER,
        age: timedelta = timedelta(0),
        kid: str = KID,
    ) -> str:
        now = datetime.now(UTC) - age
        claims = {
            "iss": issuer,
            "sub": sub,
            "preferred_username": f"user{sub}",
            "iat": now,
            "exp": now + timedelta(hours=1),
        }
        return jwt.encode(
            claims, key or signing_key, algorithm="RS256", headers={"kid": kid}
        )

    return make
