import socket
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from catalog.main import app
from catalog.security import TokenVerifier

URL = "/api/catalog/me/tournaments"
TEAM = [{"species": s} for s in ("a", "b", "c", "d", "e", "f")]


def payload(**changes: Any) -> dict[str, Any]:
    body = {
        "name": "Local league",
        "date": "2026-11-21T14:00:00+01:00",
        "organizer": "Some shop",
        "player_count": 12,
        "entries": [
            {"name": "Zoé", "placing": 2},
            {
                "name": "Paul",
                "country": "FR",
                "placing": 1,
                "wins": 5,
                "losses": 1,
                "ties": 0,
                "team": [
                    {
                        "species": "raichu-mega-x",
                        "item": "Raichunite X",
                        "ability": "Lightning Rod",
                        "tera_type": "Water",
                        "moves": ["Fake Out", "Protect"],
                    },
                    *TEAM[1:],
                ],
            },
        ],
    }
    return body | changes


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_post_without_token(auth_client: TestClient) -> None:
    response = auth_client.post(URL, json=payload())
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_get_without_token(auth_client: TestClient) -> None:
    assert auth_client.get(URL).status_code == 401


def test_post_with_valid_token(auth_client: TestClient, make_token) -> None:
    response = auth_client.post(URL, json=payload(), headers=bearer(make_token()))
    assert response.status_code == 201
    body = response.json()
    assert (body["source"], body["verified"]) == ("user", False)
    assert body["date"] == "2026-11-21T13:00:00Z"
    assert "submitted_by" not in body
    assert body["matches"] == []

    paul, zoe = body["entries"]
    assert (paul["name"], paul["placing"], paul["player"]) == ("Paul", 1, None)
    assert (paul["wins"], paul["losses"], paul["ties"]) == (5, 1, 0)
    assert [m["slot"] for m in paul["team"]] == [1, 2, 3, 4, 5, 6]
    assert paul["team"][0] == {
        "slot": 1,
        "species": "raichu-mega-x",
        "item": "Raichunite X",
        "ability": "Lightning Rod",
        "tera_type": "Water",
        "moves": ["Fake Out", "Protect"],
    }
    # Unknown record stays unknown rather than 0-0-0
    assert (zoe["wins"], zoe["losses"], zoe["ties"], zoe["team"]) == (
        None,
        None,
        None,
        [],
    )

    detail = auth_client.get(f"/api/catalog/tournaments/{body['id']}").json()
    assert detail == body


@pytest.mark.parametrize(
    "token_args",
    [
        {"key": "other"},
        {"issuer": "someone-else"},
        {"age": timedelta(hours=2)},
        {"kid": "unknown-key"},
    ],
    ids=["other key", "wrong issuer", "expired", "unknown kid"],
)
def test_invalid_token(
    auth_client: TestClient, make_token, other_key, token_args: dict
) -> None:
    if token_args.get("key") == "other":
        token_args = {"key": other_key}
    response = auth_client.post(
        URL, json=payload(), headers=bearer(make_token(**token_args))
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired token"}


def test_malformed_token(auth_client: TestClient) -> None:
    response = auth_client.post(URL, json=payload(), headers=bearer("not-a-jwt"))
    assert response.status_code == 401


def test_auth_unreachable(auth_client: TestClient, make_token) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    app.state.verifier = TokenVerifier(f"http://127.0.0.1:{port}/jwks", "test-issuer")
    response = auth_client.get(URL, headers=bearer(make_token()))
    assert response.status_code == 503


def test_jwks_fetched_once(auth_client: TestClient, make_token, jwks_server) -> None:
    for _ in range(3):
        assert auth_client.get(URL, headers=bearer(make_token())).status_code == 200
    assert jwks_server.requests == 1


def test_list_mine_only(auth_client: TestClient, make_token) -> None:
    for sub, name in [("1", "Mine A"), ("2", "Theirs"), ("1", "Mine B")]:
        response = auth_client.post(
            URL, json=payload(name=name), headers=bearer(make_token(sub=sub))
        )
        assert response.status_code == 201
    mine = auth_client.get(URL, headers=bearer(make_token(sub="1"))).json()
    assert sorted(t["name"] for t in mine) == ["Mine A", "Mine B"]


def test_public_list_and_source_filter(
    auth_client: TestClient, make_token, tournament_id: int
) -> None:
    auth_client.post(URL, json=payload(), headers=bearer(make_token()))

    def names(**params: str) -> list[str]:
        response = auth_client.get("/api/catalog/tournaments", params=params)
        return [(t["name"], t["source"], t["verified"]) for t in response.json()]

    assert names() == [
        ("Local league", "user", False),
        ("Regional", "limitless", True),
    ]
    assert names(source="user") == [("Local league", "user", False)]
    assert names(source="limitless") == [("Regional", "limitless", True)]
    response = auth_client.get("/api/catalog/tournaments", params={"source": "x"})
    assert response.status_code == 422


def entries_with(**winner_changes: Any) -> list[dict]:
    return [{"name": "Paul", "placing": 1, "team": TEAM} | winner_changes]


@pytest.mark.parametrize(
    "changes",
    [
        {"entries": entries_with(team=[])},
        {"entries": entries_with(team=TEAM[:5])},
        {"entries": entries_with(team=[*TEAM[:5], TEAM[0]])},
        {"entries": entries_with(placing=2)},
        {"entries": entries_with() + entries_with()},
        {"entries": entries_with() + [{"name": "Zoé", "placing": 2, "team": TEAM[:1]}]},
        {"entries": []},
        {"entries": [{"name": f"P{i}", "placing": i} for i in range(1, 18)]},
        {"player_count": 1},
        {"player_count": 4, "entries": entries_with() + [{"name": "Z", "placing": 5}]},
        {"entries": entries_with(team=[{"species": "Raichu"}, *TEAM[1:]])},
        {"entries": entries_with(country="fr")},
        {"date": "2026-11-21T14:00:00"},
        {"date": (datetime.now(UTC) + timedelta(days=3)).isoformat()},
        {"format": "M-B"},
        {"name": "   "},
        {"verified": True},
    ],
    ids=[
        "winner without team",
        "partial team",
        "duplicate species",
        "no winner",
        "two winners",
        "partial team of another entry",
        "no entries",
        "beyond top 16",
        "one player",
        "placing beyond player count",
        "species not canonical",
        "lowercase country",
        "naive date",
        "future date",
        "other format",
        "blank name",
        "field set by the server",
    ],
)
def test_rejected_input(auth_client: TestClient, make_token, changes: dict) -> None:
    response = auth_client.post(
        URL, json=payload(**changes), headers=bearer(make_token())
    )
    assert response.status_code == 422
    assert auth_client.get(URL, headers=bearer(make_token())).json() == []
