"""Клієнт OIDC для id.voronin.app: вхід кодом із PKCE (публічний клієнт, без секрету), docs/auth.md.

Сайт — звичайний клієнт OpenID Connect: браузер іде на `authorization_endpoint` id, повертається
на `/api/v1/auth/callback` з кодом, сервер міняє код на токени в `token_endpoint` і перевіряє
id_token сам — підпис ключами id (JWKS), `iss`, `aud`, строк і `nonce`. Секрету клієнта немає:
від підміни коду захищає PKCE (S256), від чужої відповіді — `state` і `nonce`.

Адреси id читає з discovery (`/.well-known/openid-configuration`) один раз і тримає в памʼяті;
ключі — теж, а невідомий `kid` (id змінив ключ) перечитує, не частіше ніж раз на `JWKS_REFRESH`.

Вихід з id (OpenID Connect Back-Channel Logout 1.0) приходить `logout_token` — теж JWT, підписаний
id; `verify_logout_token` перевіряє його так само, плюс подію виходу й відсутність `nonce`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlencode

import jwt

#: Подія back-channel logout у `events` (OIDC Back-Channel Logout 1.0, § 2.4).
LOGOUT_EVENT = "http://schemas.openid.net/event/backchannel-logout"
#: Алгоритми підпису, які приймаємо від id (ZITADEL підписує RS256).
ALGORITHMS = ["RS256", "ES256"]
#: Невідомий `kid` перечитує JWKS не частіше ніж раз на стільки секунд.
JWKS_REFRESH = 60.0
#: Розбіжність годинників із id, секунд.
LEEWAY = 60
TIMEOUT = 10.0
MAX_BYTES = 256 * 1024


class IdError(Exception):
    """id.voronin.app недоступний, відповів помилкою чи дав токен, який не пройшов перевірку."""


class Http(Protocol):
    """HTTP до id: у застосунку — `UrllibHttp`, у тестах — підробка."""

    def get_json(self, url: str) -> dict[str, Any]: ...

    def post_form(self, url: str, data: Mapping[str, str]) -> dict[str, Any]: ...


class UrllibHttp:
    """Стандартна бібліотека: 10 секунд, не більше 256 КБ, лише JSON-обʼєкт."""

    def get_json(self, url: str) -> dict[str, Any]:
        return self._send(urllib.request.Request(url, headers={"Accept": "application/json"}))

    def post_form(self, url: str, data: Mapping[str, str]) -> dict[str, Any]:
        body = urlencode(dict(data)).encode("ascii")
        request = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
        )
        return self._send(request)

    def _send(self, request: urllib.request.Request) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 — адреси з discovery id
                raw = response.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raw = exc.read(MAX_BYTES + 1)
            raise IdError(f"id відповів {exc.code}: {raw[:300].decode('utf-8', 'replace')}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise IdError(f"id недоступний: {exc}") from exc
        if len(raw) > MAX_BYTES:
            raise IdError("відповідь id завелика")
        try:
            payload = json.loads(raw)
        except ValueError as exc:
            raise IdError("відповідь id — не JSON") from exc
        if not isinstance(payload, dict):
            raise IdError("відповідь id — не JSON-обʼєкт")
        return payload


def code_challenge(verifier: str) -> str:
    """PKCE S256: base64url(SHA-256(verifier)) без «=»."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass(slots=True)
class IdClient:
    issuer: str
    client_id: str
    redirect_uri: str
    http: Http = field(default_factory=UrllibHttp)
    clock: Any = time.time
    _discovery: dict[str, Any] | None = field(default=None, init=False, repr=False)
    _keys: dict[str, jwt.PyJWK] = field(default_factory=dict, init=False, repr=False)
    _keys_loaded_at: float = field(default=float("-inf"), init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def __post_init__(self) -> None:
        self.issuer = self.issuer.rstrip("/")

    # --- адреси -------------------------------------------------------------

    def discovery(self) -> dict[str, Any]:
        if self._discovery is None:
            document = self.http.get_json(f"{self.issuer}/.well-known/openid-configuration")
            if str(document.get("issuer", "")).rstrip("/") != self.issuer:
                raise IdError("discovery id назвав іншого видавця")
            for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
                if not isinstance(document.get(key), str):
                    raise IdError(f"у discovery id немає {key}")
            self._discovery = document
        return self._discovery

    def authorize_url(self, state: str, nonce: str, verifier: str, *, prompt: str | None = None) -> str:
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openid profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge(verifier),
            "code_challenge_method": "S256",
        }
        if prompt:
            params["prompt"] = prompt
        return f"{self.discovery()['authorization_endpoint']}?{urlencode(params)}"

    def end_session_url(self, post_logout: str, id_token_hint: str | None = None) -> str | None:
        """Вихід з id і повернення на `post_logout`; `None` — id не оголошує `end_session_endpoint`.

        З `id_token_hint` id закриває саме ту свою сесію (`sid` токена) й одразу повертає на сайт;
        без нього показує сторінку вибору, яку сесію закрити. Прострочений токен як підказка годиться.
        """
        endpoint = self.discovery().get("end_session_endpoint")
        if not isinstance(endpoint, str):
            return None
        params = {"client_id": self.client_id, "post_logout_redirect_uri": post_logout}
        if id_token_hint:
            params["id_token_hint"] = id_token_hint
        return f"{endpoint}?{urlencode(params)}"

    # --- токени -------------------------------------------------------------

    def exchange(self, code: str, verifier: str, nonce: str) -> tuple[dict[str, Any], str]:
        """Код → (перевірені claim'и id_token, сам id_token)."""
        response = self.http.post_form(
            self.discovery()["token_endpoint"],
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "client_id": self.client_id,
                "code_verifier": verifier,
            },
        )
        id_token = response.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise IdError("id не віддав id_token")
        claims = self._decode(id_token, require=["exp", "iat", "sub"])
        received = claims.get("nonce")
        if not isinstance(received, str) or not received or received != nonce:
            raise IdError("nonce id_token не збігається")
        return claims, id_token

    def verify_logout_token(self, token: str) -> tuple[str | None, str | None]:
        """`logout_token` → (sid, sub); хоч одне з них є. Інакше `IdError`."""
        claims = self._decode(token, require=["iat"])
        events = claims.get("events")
        if not isinstance(events, dict) or LOGOUT_EVENT not in events:
            raise IdError("logout_token без події виходу")
        if "nonce" in claims:
            raise IdError("logout_token не може мати nonce")
        sid = claims.get("sid") if isinstance(claims.get("sid"), str) and claims.get("sid") else None
        sub = claims.get("sub") if isinstance(claims.get("sub"), str) and claims.get("sub") else None
        if sid is None and sub is None:
            raise IdError("logout_token без sid і sub")
        return sid, sub

    def _decode(self, token: str, *, require: list[str]) -> dict[str, Any]:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise IdError(f"токен id пошкоджений: {exc}") from exc
        key = self._key(str(header.get("kid") or ""))
        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=ALGORITHMS,
                audience=self.client_id,
                issuer=self.issuer,
                leeway=LEEWAY,
                options={"require": ["iss", "aud", *require]},
            )
        except jwt.PyJWTError as exc:
            raise IdError(f"токен id не пройшов перевірку: {exc}") from exc
        # Кілька адресатів (ZITADEL додає id проєкту): тоді `azp` має бути нашим клієнтом.
        audience = claims.get("aud")
        if isinstance(audience, list) and len(audience) > 1 and claims.get("azp") != self.client_id:
            raise IdError("токен id видано іншому клієнту (azp)")
        return claims

    def _key(self, kid: str) -> jwt.PyJWK:
        with self._lock:
            if kid not in self._keys and self.clock() - self._keys_loaded_at >= JWKS_REFRESH:
                self._load_keys()
            key = self._keys.get(kid)
            if key is None and not kid and len(self._keys) == 1:
                key = next(iter(self._keys.values()))
        if key is None:
            raise IdError("токен id підписано невідомим ключем")
        return key

    def _load_keys(self) -> None:
        document = self.http.get_json(self.discovery()["jwks_uri"])
        keys: dict[str, jwt.PyJWK] = {}
        for item in document.get("keys") or []:
            if not isinstance(item, dict) or item.get("use", "sig") != "sig":
                continue
            try:
                key = jwt.PyJWK.from_dict(item)
            except jwt.PyJWTError:
                continue  # невідомий тип ключа — не наш
            keys[str(item.get("kid") or "")] = key
        self._keys = keys
        self._keys_loaded_at = self.clock()
