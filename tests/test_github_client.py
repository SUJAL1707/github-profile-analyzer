"""Tests for src.github_client. All HTTP calls are mocked."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import requests

from src import github_client as gc


def make_response(
    status: int = 200,
    json_data: Any = None,
    headers: dict[str, str] | None = None,
    next_url: str | None = None,
) -> MagicMock:
    """Build a fake requests.Response."""
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status
    resp.json.return_value = json_data
    resp.headers = headers or {}
    resp.links = {"next": {"url": next_url}} if next_url else {}
    return resp


@pytest.fixture(autouse=True)
def no_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure a real token on the dev machine never leaks into tests."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)


# ----------------------------- validation ---------------------------------- #
@pytest.mark.parametrize("name", ["octocat", "a", "foo-bar", "A1-b2", "x" * 39])
def test_valid_usernames(name: str) -> None:
    assert gc.is_valid_username(name)


@pytest.mark.parametrize(
    "name", ["", " ", "-foo", "foo-", "foo--bar", "foo bar", "foo/bar", "x" * 40]
)
def test_invalid_usernames(name: str) -> None:
    assert not gc.is_valid_username(name)


# ----------------------------- fetch_user ---------------------------------- #
@patch("src.github_client.requests.get")
def test_fetch_user_success(mock_get: MagicMock) -> None:
    mock_get.return_value = make_response(json_data={"login": "octocat"})
    assert gc.fetch_user("octocat") == {"login": "octocat"}
    args, kwargs = mock_get.call_args
    assert args[0] == "https://api.github.com/users/octocat"
    assert kwargs["timeout"] == gc.DEFAULT_TIMEOUT
    assert "Authorization" not in kwargs["headers"]


@patch("src.github_client.requests.get")
def test_token_is_sent_when_set(
    mock_get: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "abc123")
    mock_get.return_value = make_response(json_data={"login": "octocat"})
    gc.fetch_user("octocat")
    assert mock_get.call_args.kwargs["headers"]["Authorization"] == "Bearer abc123"


@patch("src.github_client.requests.get")
def test_fetch_user_404(mock_get: MagicMock) -> None:
    mock_get.return_value = make_response(status=404)
    with pytest.raises(gc.UserNotFoundError):
        gc.fetch_user("nobody")


@pytest.mark.parametrize("status", [403, 429])
@patch("src.github_client.requests.get")
def test_rate_limit(mock_get: MagicMock, status: int) -> None:
    mock_get.return_value = make_response(
        status=status,
        headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1700000000"},
    )
    with pytest.raises(gc.RateLimitError) as exc_info:
        gc.fetch_user("octocat")
    assert exc_info.value.reset_at == datetime.fromtimestamp(
        1700000000, tz=timezone.utc
    )


@patch("src.github_client.requests.get")
def test_403_without_rate_limit_is_generic_error(mock_get: MagicMock) -> None:
    mock_get.return_value = make_response(
        status=403, headers={"x-ratelimit-remaining": "42"}
    )
    with pytest.raises(gc.GitHubAPIError) as exc_info:
        gc.fetch_user("octocat")
    assert exc_info.value.status_code == 403


@patch("src.github_client.requests.get")
def test_server_error(mock_get: MagicMock) -> None:
    mock_get.return_value = make_response(status=502)
    with pytest.raises(gc.GitHubAPIError):
        gc.fetch_user("octocat")


@patch("src.github_client.requests.get", side_effect=requests.Timeout())
def test_timeout(_mock_get: MagicMock) -> None:
    with pytest.raises(gc.GitHubTimeoutError):
        gc.fetch_user("octocat")


@patch("src.github_client.requests.get", side_effect=requests.ConnectionError())
def test_network_error(_mock_get: MagicMock) -> None:
    with pytest.raises(gc.GitHubNetworkError):
        gc.fetch_user("octocat")


@patch("src.github_client.requests.get")
def test_invalid_json(mock_get: MagicMock) -> None:
    resp = make_response()
    resp.json.side_effect = ValueError("bad json")
    mock_get.return_value = resp
    with pytest.raises(gc.GitHubAPIError):
        gc.fetch_user("octocat")


# ----------------------------- fetch_repos --------------------------------- #
@patch("src.github_client.requests.get")
def test_fetch_repos_single_page(mock_get: MagicMock) -> None:
    mock_get.return_value = make_response(json_data=[{"name": "a"}, {"name": "b"}])
    result = gc.fetch_repos("octocat")
    assert [r["name"] for r in result.repos] == ["a", "b"]
    assert result.truncated is False
    assert mock_get.call_args.kwargs["params"] == {"per_page": 100, "sort": "updated"}


@patch("src.github_client.requests.get")
def test_fetch_repos_empty(mock_get: MagicMock) -> None:
    mock_get.return_value = make_response(json_data=[])
    result = gc.fetch_repos("octocat")
    assert result.repos == []
    assert result.truncated is False


@patch("src.github_client.requests.get")
def test_fetch_repos_follows_pagination(mock_get: MagicMock) -> None:
    mock_get.side_effect = [
        make_response(json_data=[{"name": "p1"}], next_url="https://next/2"),
        make_response(json_data=[{"name": "p2"}]),
    ]
    result = gc.fetch_repos("octocat")
    assert [r["name"] for r in result.repos] == ["p1", "p2"]
    assert result.truncated is False
    second_call = mock_get.call_args_list[1]
    assert second_call.args[0] == "https://next/2"
    assert second_call.kwargs["params"] is None


@patch("src.github_client.requests.get")
def test_fetch_repos_truncates_after_max_pages(mock_get: MagicMock) -> None:
    mock_get.side_effect = [
        make_response(json_data=[{"name": f"p{i}"}], next_url=f"https://next/{i + 1}")
        for i in range(1, 5)
    ]
    result = gc.fetch_repos("octocat")
    assert len(result.repos) == 3
    assert result.truncated is True
    assert mock_get.call_count == 3


@patch("src.github_client.requests.get")
def test_fetch_repos_rate_limited_midway(mock_get: MagicMock) -> None:
    mock_get.side_effect = [
        make_response(json_data=[{"name": "p1"}], next_url="https://next/2"),
        make_response(status=403, headers={"x-ratelimit-remaining": "0"}),
    ]
    with pytest.raises(gc.RateLimitError) as exc_info:
        gc.fetch_repos("octocat")
    assert exc_info.value.reset_at is None
