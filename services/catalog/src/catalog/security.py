"""Access tokens issued by auth, checked against the keys it publishes."""

import os
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


@dataclass(frozen=True)
class User:
    id: str
    username: str | None


class TokenVerifier:
    """Verifies RS256 tokens with the JWKS of auth, fetched over HTTP.

    PyJWKClient keeps the key set for five minutes, and fetches it again
    early when a token names an unknown key id (after a key rotation).
    """

    def __init__(self, jwks_url: str, issuer: str):
        self._client = jwt.PyJWKClient(jwks_url, lifespan=300, timeout=5)
        self._issuer = issuer

    @classmethod
    def from_env(cls) -> "TokenVerifier":
        return cls(
            os.environ.get(
                "AUTH_JWKS_URL", "http://auth:8000/api/auth/.well-known/jwks.json"
            ),
            os.environ.get("AUTH_ISSUER", "mewlytics-auth"),
        )

    def verify(self, token: str) -> User:
        """Return the token's user. Raises jwt.PyJWTError if it is not valid."""
        signing_key = self._client.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=self._issuer,
            options={"require": ["iss", "sub", "iat", "exp"]},
        )
        return User(id=claims["sub"], username=claims.get("preferred_username"))


_bearer = HTTPBearer()


def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
) -> User:
    """The authenticated user. A plain def: PyJWKClient does blocking I/O."""
    verifier: TokenVerifier = request.app.state.verifier
    try:
        return verifier.verify(credentials.credentials)
    except jwt.PyJWKClientConnectionError:
        # auth is down: the token may well be valid
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cannot check the token right now",
        ) from None
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
