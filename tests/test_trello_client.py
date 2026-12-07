"""Tests for src/trello_client.py — credentials, error mapping, redaction."""

from __future__ import annotations

import io
import json
from unittest.mock import patch
from urllib import error

import pytest

from src.trello_client import (
    DEFAULT_TIMEOUT_SECONDS,
    STATUS_BAD_RESPONSE,
    STATUS_NO_KEY,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_RATE_LIMITED,
    STATUS_REQUEST_FAILED,
    STATUS_UNAUTHORIZED,
    TrelloClient,
    TrelloCredentials,
    _resolve_timeout,
    credentials,
    redact,
)

_CREDS = TrelloCredentials("kkkkkkkk", "tttttttt")


def _client(sleeper=lambda _seconds: None) -> TrelloClient:
    return TrelloClient(creds=_CREDS, sleeper=sleeper)


class _Response(io.BytesIO):
    """Minimal stand-in for the object urlopen returns as a context manager."""

    def __enter__(self):  # noqa: D105 - context manager plumbing
        return self

    def __exit__(self, *_exc) -> bool:  # noqa: D105
        self.close()
        return False


def _json_response(payload) -> _Response:
    return _Response(json.dumps(payload).encode("utf-8"))


def _http_error(code: int) -> error.HTTPError:
    return error.HTTPError(
        "https://api.trello.com/1/x", code, "boom", {}, io.BytesIO(b"boom")
    )


# --- credentials ------------------------------------------------------------


def test_credentials_prefer_exported_environment(monkeypatch):
    monkeypatch.setenv("TRELLO_API_KEY", " exported-key ")
    monkeypatch.setenv("TRELLO_API_TOKEN", "exported-token")
    with patch("src.trello_client._load_dotenv") as load:
        creds = credentials()
    load.assert_not_called()
    assert creds == TrelloCredentials("exported-key", "exported-token")
    assert creds.present


def test_credentials_fall_back_to_dotenv(monkeypatch):
    monkeypatch.delenv("TRELLO_API_KEY", raising=False)
    monkeypatch.delenv("TRELLO_API_TOKEN", raising=False)

    def fake_load() -> None:
        monkeypatch.setenv("TRELLO_API_KEY", "file-key")
        monkeypatch.setenv("TRELLO_API_TOKEN", "file-token")

    with patch("src.trello_client._load_dotenv", side_effect=fake_load):
        creds = credentials()
    assert creds == TrelloCredentials("file-key", "file-token")


def test_credentials_missing_token_is_not_present(monkeypatch):
    monkeypatch.setenv("TRELLO_API_KEY", "only-key")
    monkeypatch.delenv("TRELLO_API_TOKEN", raising=False)
    with patch("src.trello_client._load_dotenv"):
        creds = credentials()
    assert not creds.present


@pytest.mark.parametrize(
    "raw, expected",
    [("", DEFAULT_TIMEOUT_SECONDS), ("nonsense", DEFAULT_TIMEOUT_SECONDS),
     ("0", DEFAULT_TIMEOUT_SECONDS), ("-4", DEFAULT_TIMEOUT_SECONDS), ("2.5", 2.5)],
)
def test_resolve_timeout(monkeypatch, raw, expected):
    monkeypatch.setenv("TRELLO_API_TIMEOUT", raw)
    assert _resolve_timeout() == expected


# --- redaction --------------------------------------------------------------


def test_redact_removes_key_and_token():
    text = "GET /boards?key=kkkkkkkk&token=tttttttt failed"
    cleaned = redact(text, _CREDS)
    assert "kkkkkkkk" not in cleaned
    assert "tttttttt" not in cleaned


def test_redact_tolerates_empty_credentials():
    assert redact("plain text", TrelloCredentials("", "")) == "plain text"


# --- request status mapping -------------------------------------------------


def test_missing_credentials_short_circuit(monkeypatch):
    monkeypatch.delenv("TRELLO_API_KEY", raising=False)
    monkeypatch.delenv("TRELLO_API_TOKEN", raising=False)
    with patch("src.trello_client._load_dotenv"), patch(
        "src.trello_client.request.urlopen"
    ) as urlopen:
        result = TrelloClient().verify()
    urlopen.assert_not_called()
    assert result.status == STATUS_NO_KEY
    assert not result.ok


def test_verify_returns_member_payload():
    payload = {"id": "1", "username": "mk", "fullName": "MK"}
    with patch("src.trello_client.request.urlopen", return_value=_json_response(payload)):
        result = _client().verify()
    assert result.status == STATUS_OK
    assert result.data["username"] == "mk"


def test_401_maps_to_unauthorized():
    with patch("src.trello_client.request.urlopen", side_effect=_http_error(401)):
        assert _client().verify().status == STATUS_UNAUTHORIZED


def test_404_maps_to_not_found():
    with patch("src.trello_client.request.urlopen", side_effect=_http_error(404)):
        assert _client().lists("board").status == STATUS_NOT_FOUND


def test_429_retries_then_reports_rate_limited():
    slept: list[float] = []
    errors = [_http_error(429) for _ in range(5)]

    def side_effect(*_a, **_kw):
        raise errors.pop(0)

    with patch("src.trello_client.request.urlopen", side_effect=side_effect) as urlopen:
        result = _client(sleeper=slept.append).boards()
    assert result.status == STATUS_RATE_LIMITED
    assert urlopen.call_count > 1
    assert slept


def test_429_then_success_recovers():
    responses = [_http_error(429), _json_response([{"id": "b1", "name": "Board"}])]

    def side_effect(*_a, **_kw):
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    with patch("src.trello_client.request.urlopen", side_effect=side_effect):
        result = _client().boards()
    assert result.status == STATUS_OK
    assert result.data[0]["name"] == "Board"


def test_url_error_maps_to_request_failed():
    with patch(
        "src.trello_client.request.urlopen", side_effect=error.URLError("offline")
    ):
        assert _client().verify().status == STATUS_REQUEST_FAILED


def test_malformed_json_maps_to_bad_response():
    with patch(
        "src.trello_client.request.urlopen", return_value=_Response(b"not json")
    ):
        assert _client().verify().status == STATUS_BAD_RESPONSE


def test_failure_detail_never_leaks_credentials():
    with patch(
        "src.trello_client.request.urlopen",
        side_effect=error.URLError("failed for key=kkkkkkkk&token=tttttttt"),
    ):
        detail = _client().verify().detail
    assert "kkkkkkkk" not in detail and "tttttttt" not in detail


# --- credential transport ---------------------------------------------------


def test_credentials_travel_in_authorization_header_not_the_url():
    captured = {}

    def side_effect(req, timeout=None):  # noqa: ARG001
        captured["url"] = req.full_url
        captured["authorization"] = req.get_header("Authorization")
        return _json_response({"id": "1", "username": "mk"})

    with patch("src.trello_client.request.urlopen", side_effect=side_effect):
        result = _client().verify()
    assert result.status == STATUS_OK
    assert captured["authorization"] == 'Trello key="kkkkkkkk", token="tttttttt"'
    assert "kkkkkkkk" not in captured["url"]
    assert "tttttttt" not in captured["url"]
    assert "key=" not in captured["url"]
    assert "token=" not in captured["url"]
    # Non-secret parameters still ride in the query string.
    assert "fields=" in captured["url"]


def test_write_requests_keep_credentials_out_of_the_url():
    captured = {}

    def side_effect(req, timeout=None):  # noqa: ARG001
        captured["method"] = req.get_method()
        captured["url"] = req.full_url
        captured["authorization"] = req.get_header("Authorization")
        return _json_response({"id": "c1"})

    with patch("src.trello_client.request.urlopen", side_effect=side_effect):
        result = _client().create_card(list_id="list-1", name="Ship it")
    assert result.status == STATUS_OK
    assert captured["method"] == "POST"
    assert "kkkkkkkk" not in captured["url"] and "tttttttt" not in captured["url"]
    assert "kkkkkkkk" in captured["authorization"]
    assert "tttttttt" in captured["authorization"]
    # The card payload itself is still a query parameter, just not a secret one.
    assert "idList=list-1" in captured["url"]


# --- write endpoints --------------------------------------------------------


def test_create_card_posts_to_cards_endpoint():
    captured = {}

    def side_effect(req, timeout=None):  # noqa: ARG001
        captured["method"] = req.get_method()
        captured["url"] = req.full_url
        return _json_response({"id": "c1"})

    with patch("src.trello_client.request.urlopen", side_effect=side_effect):
        result = _client().create_card(list_id="list-1", name="Ship it")
    assert result.status == STATUS_OK
    assert captured["method"] == "POST"
    assert "/cards" in captured["url"]


def test_update_card_without_changes_is_a_no_op():
    with patch("src.trello_client.request.urlopen") as urlopen:
        result = _client().update_card("c1")
    urlopen.assert_not_called()
    assert result.status == STATUS_OK


def test_archive_card_closes_the_card():
    captured = {}

    def side_effect(req, timeout=None):  # noqa: ARG001
        captured["method"] = req.get_method()
        captured["url"] = req.full_url
        return _json_response({"id": "c1", "closed": True})

    with patch("src.trello_client.request.urlopen", side_effect=side_effect):
        result = _client().archive_card("c1")
    assert result.status == STATUS_OK
    assert captured["method"] == "PUT"
    assert "/cards/c1" in captured["url"]
    assert "closed=true" in captured["url"]
