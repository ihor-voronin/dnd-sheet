"""Короткі токени для homebrew.voronin.app і відкриті ключі для їх перевірки (JWKS).

dnd-sheet ходить у бібліотеку гравця на homebrew від його імені: підписує Ed25519 JWT на ≤ 60 с
(`iss` dnd, `aud` homebrew, `sub` — `sub` гравця в id.voronin.app, `scope` library:read), а homebrew
перевіряє підпис ключами з `/.well-known/jwks.json` (voronin.app.homebrew docs/dnd-integration.md).

Ключі — `DNDSHEET_HOMEBREW_SIGNING_KEYS`: закриті ключі Ed25519 (32 байти, base64url) через кому,
у deploy/secrets/prod.env (git-crypt). Підписує перший, у JWKS — усі. Заміна ключа: дописати новий
у кінець (його вже видно в JWKS), задеплоїти, за хвилину перенести на початок і задеплоїти ще раз;
старий прибрати, коли токенів ним уже нема (через хвилину).
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from collections.abc import Sequence
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ISSUER = "https://dnd.voronin.app"
AUDIENCE = "https://homebrew.voronin.app"
SCOPE = "library:read"
#: Скільки живе токен; homebrew приймає не більше 60 с.
LIFETIME = 50


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class HomebrewSigner:
    def __init__(self, keys: Sequence[Ed25519PrivateKey]) -> None:
        if not keys:
            raise ValueError("потрібен хоча б один ключ")
        self._keys = list(keys)
        self._public = [self._jwk(key) for key in self._keys]

    @classmethod
    def from_env(cls, value: str) -> HomebrewSigner | None:
        """`DNDSHEET_HOMEBREW_SIGNING_KEYS`; порожнє — homebrew вимкнено."""
        items = [item.strip() for item in value.split(",") if item.strip()]
        if not items:
            return None
        return cls([Ed25519PrivateKey.from_private_bytes(_unb64(item)) for item in items])

    @staticmethod
    def generate() -> str:
        """Новий ключ для змінної середовища (scripts і тести)."""
        from cryptography.hazmat.primitives.serialization import NoEncryption, PrivateFormat  # noqa: PLC0415

        raw = Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        return _b64(raw)

    @staticmethod
    def _jwk(key: Ed25519PrivateKey) -> dict[str, str]:
        x = _b64(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
        # kid — відбиток ключа за RFC 7638 (канонічний JSON обовʼязкових полів, SHA-256).
        thumbprint = json.dumps({"crv": "Ed25519", "kty": "OKP", "x": x}, separators=(",", ":"), sort_keys=True)
        kid = _b64(hashlib.sha256(thumbprint.encode("ascii")).digest())[:16]
        return {"kty": "OKP", "crv": "Ed25519", "x": x, "kid": kid, "use": "sig", "alg": "EdDSA"}

    def jwks(self) -> dict[str, Any]:
        return {"keys": list(self._public)}

    def token(self, subject: str, now: float | None = None) -> str:
        issued = int(now if now is not None else time.time())
        claims = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": subject,
            "scope": SCOPE,
            "iat": issued,
            "exp": issued + LIFETIME,
        }
        return jwt.encode(claims, self._keys[0], algorithm="EdDSA", headers={"kid": self._public[0]["kid"]})
