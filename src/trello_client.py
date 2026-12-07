"""Dependency-free Trello REST client for board/list/card synchronisation.

Mirrors the conventions established by :mod:`src.openrouter_client`:

* stdlib ``urllib`` only — a clean install must not need extra pip packages.
* every failure becomes a status constant on a :class:`TrelloResult`; no
  network or parsing error is ever raised into the evdev hotkey thread.
* credentials load from an exported environment variable first, then from a
  repository ``.env`` file, and are never written to a log line.

Trello authenticates with a *pair*: a public API key identifying the Power-Up
and a private token granting access to one member's data. Both travel in the
``Authorization`` header on every request — never in the URL query string, which
leaks into proxy and access logs, shell history, and error messages. See
``docs/trello-setup.md`` for how to mint them.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, NamedTuple
from urllib import error, parse, request

from .openrouter_client import _load_dotenv

TRELLO_API_BASE = "https://api.trello.com/1"
TRELLO_API_KEY_ENV = "TRELLO_API_KEY"
TRELLO_API_TOKEN_ENV = "TRELLO_API_TOKEN"
TRELLO_TIMEOUT_ENV = "TRELLO_API_TIMEOUT"
DEFAULT_TIMEOUT_SECONDS = 15.0

STATUS_OK = "ok"
STATUS_NO_KEY = "no_key"
STATUS_UNAUTHORIZED = "unauthorized"
STATUS_NOT_FOUND = "not_found"
STATUS_RATE_LIMITED = "rate_limited"
STATUS_HTTP_ERROR = "http_error"
STATUS_REQUEST_FAILED = "request_failed"
STATUS_BAD_RESPONSE = "bad_response"

# Trello answers 429 with a Retry-After; these bound our own polite backoff.
_RETRY_ATTEMPTS = 3
_RETRY_BASE_SECONDS = 0.5


class TrelloResult(NamedTuple):
    """Outcome of one Trello call: never raises, always carries a status."""

    status: str
    data: Any
    detail: str

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK


class TrelloCredentials(NamedTuple):
    """The public key / private token pair Trello requires on every call."""

    key: str
    token: str

    @property
    def present(self) -> bool:
        return bool(self.key and self.token)


def credentials() -> TrelloCredentials:
    """Return the Trello key/token, loading ``.env`` on demand.

    An exported variable always wins over the file, matching
    :func:`src.openrouter_client.api_key`. Absence yields empty strings rather
    than an exception so callers can render STATUS_NO_KEY guidance.
    """
    key = (os.environ.get(TRELLO_API_KEY_ENV) or "").strip()
    token = (os.environ.get(TRELLO_API_TOKEN_ENV) or "").strip()
    if key and token:
        return TrelloCredentials(key, token)
    _load_dotenv()
    return TrelloCredentials(
        (os.environ.get(TRELLO_API_KEY_ENV) or "").strip(),
        (os.environ.get(TRELLO_API_TOKEN_ENV) or "").strip(),
    )


def _resolve_timeout() -> float:
    raw = (os.environ.get(TRELLO_TIMEOUT_ENV) or "").strip()
    if not raw:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_TIMEOUT_SECONDS


def redact(text: str, creds: TrelloCredentials) -> str:
    """Strip credential material out of a string bound for a log or overlay."""
    cleaned = text
    for secret in (creds.token, creds.key):
        if secret:
            cleaned = cleaned.replace(secret, "***")
    return cleaned


def _authorization_header(creds: TrelloCredentials) -> str:
    """Build the Authorization header carrying the key/token pair.

    Credentials must not appear in the request URL: query strings leak into
    proxy and access logs, shell history, and URLError messages.
    """
    return f'Trello key="{creds.key}", token="{creds.token}"'


def _classify_http_error(code: int) -> str:
    if code in (401, 403):
        return STATUS_UNAUTHORIZED
    if code == 404:
        return STATUS_NOT_FOUND
    if code == 429:
        return STATUS_RATE_LIMITED
    return STATUS_HTTP_ERROR


class TrelloClient:
    """Thin, injectable wrapper over the handful of endpoints we consume."""

    def __init__(
        self,
        *,
        logger: Any = None,
        creds: TrelloCredentials | None = None,
        timeout: float | None = None,
        sleeper: Any = time.sleep,
    ) -> None:
        self.logger = logger
        self._creds = creds
        self._timeout = timeout
        self._sleep = sleeper

    # -- plumbing ---------------------------------------------------------

    def _resolved_creds(self) -> TrelloCredentials:
        if self._creds is not None:
            return self._creds
        return credentials()

    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> TrelloResult:
        """Issue one authenticated call, retrying only on 429."""
        creds = self._resolved_creds()
        if not creds.present:
            return TrelloResult(
                STATUS_NO_KEY,
                None,
                f"set {TRELLO_API_KEY_ENV} and {TRELLO_API_TOKEN_ENV} (see docs/trello-setup.md)",
            )

        # Only non-secret parameters belong in the URL; the key/token pair goes
        # into the Authorization header below, never into the query string.
        query = {k: v for k, v in (params or {}).items() if v is not None}
        url = f"{TRELLO_API_BASE}{path}"
        if query:
            url = f"{url}?{parse.urlencode(query)}"
        timeout = self._timeout if self._timeout is not None else _resolve_timeout()

        last = TrelloResult(STATUS_REQUEST_FAILED, None, "no attempt made")
        for attempt in range(_RETRY_ATTEMPTS):
            req = request.Request(url, method=method)
            req.add_header("Accept", "application/json")
            req.add_header("Authorization", _authorization_header(creds))
            try:
                with request.urlopen(req, timeout=timeout) as resp:
                    body = resp.read().decode("utf-8", "replace")
            except error.HTTPError as exc:
                raw = exc.read().decode("utf-8", "replace")
                status = _classify_http_error(exc.code)
                last = TrelloResult(
                    status,
                    None,
                    redact(f"HTTP {exc.code}: {raw[:200]}", creds),
                )
                if status == STATUS_RATE_LIMITED and attempt + 1 < _RETRY_ATTEMPTS:
                    self._sleep(_RETRY_BASE_SECONDS * (2**attempt))
                    continue
                return last
            except error.URLError as exc:
                return TrelloResult(
                    STATUS_REQUEST_FAILED,
                    None,
                    redact(f"request failed: {exc.reason}", creds),
                )
            except (OSError, ValueError) as exc:
                return TrelloResult(
                    STATUS_REQUEST_FAILED,
                    None,
                    redact(f"request failed: {exc}", creds),
                )

            if not body.strip():
                return TrelloResult(STATUS_OK, None, "")
            try:
                return TrelloResult(STATUS_OK, json.loads(body), "")
            except ValueError:
                return TrelloResult(
                    STATUS_BAD_RESPONSE,
                    None,
                    redact(f"malformed JSON: {body[:200]}", creds),
                )
        return last

    # -- read endpoints ---------------------------------------------------

    def verify(self) -> TrelloResult:
        """Confirm the credential pair resolves to a member."""
        return self._request(
            "GET", "/members/me", {"fields": "id,username,fullName"}
        )

    def organizations(self) -> TrelloResult:
        """Return the Workspaces (organizations) the token can see."""
        return self._request(
            "GET",
            "/members/me/organizations",
            {"fields": "id,displayName,name"},
        )

    def boards(self) -> TrelloResult:
        """Return every open board, each carrying its owning organization id.

        Member-scoped rather than organization-scoped so boards with no
        Workspace still appear; the caller groups by ``idOrganization``.
        """
        return self._request(
            "GET",
            "/members/me/boards",
            {"filter": "open", "fields": "id,name,idOrganization,closed,shortUrl"},
        )

    def lists(self, board_id: str) -> TrelloResult:
        """Return the open lists on a board, in board order."""
        return self._request(
            "GET",
            f"/boards/{board_id}/lists",
            {"filter": "open", "fields": "id,name,pos"},
        )

    def cards(self, board_id: str) -> TrelloResult:
        """Return the open cards on a board with the fields we mirror."""
        return self._request(
            "GET",
            f"/boards/{board_id}/cards",
            {
                "filter": "open",
                "fields": "id,name,desc,idList,due,dateLastActivity,shortUrl,idShort",
            },
        )

    # -- write endpoints --------------------------------------------------

    def create_card(
        self,
        *,
        list_id: str,
        name: str,
        desc: str = "",
    ) -> TrelloResult:
        """Create a card at the bottom of a list."""
        return self._request(
            "POST",
            "/cards",
            {"idList": list_id, "name": name, "desc": desc, "pos": "bottom"},
        )

    def update_card(
        self,
        card_id: str,
        *,
        name: str | None = None,
        desc: str | None = None,
        list_id: str | None = None,
        closed: bool | None = None,
    ) -> TrelloResult:
        """Patch the owned fields of a card; omitted arguments stay untouched."""
        params: dict[str, Any] = {}
        if name is not None:
            params["name"] = name
        if desc is not None:
            params["desc"] = desc
        if list_id is not None:
            params["idList"] = list_id
        if closed is not None:
            params["closed"] = "true" if closed else "false"
        if not params:
            return TrelloResult(STATUS_OK, None, "no changes requested")
        return self._request("PUT", f"/cards/{card_id}", params)

    def archive_card(self, card_id: str) -> TrelloResult:
        """Archive a card, the Trello equivalent of our Done move."""
        return self.update_card(card_id, closed=True)
