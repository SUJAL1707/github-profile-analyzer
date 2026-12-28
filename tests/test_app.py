"""UI tests for app.py using Streamlit's AppTest, with the GitHub API mocked."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.github_client import (
    GitHubNetworkError,
    RateLimitError,
    RepoResult,
    UserNotFoundError,
)

APP = "../app.py"
TIMEOUT = 30


def profile(login: str) -> dict[str, Any]:
    return {
        "login": login,
        "name": login.title(),
        "avatar_url": "",
        "html_url": f"https://github.com/{login}",
        "followers": 10,
        "following": 1,
        "public_repos": 2,
    }


def repos(*languages: str | None, year: int = 2020) -> RepoResult:
    return RepoResult(
        repos=[
            {
                "name": f"r{i}",
                "language": lang,
                "stargazers_count": 5,
                "forks_count": 1,
                "fork": False,
                "created_at": f"{year + i}-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
                "html_url": f"https://github.com/x/r{i}",
            }
            for i, lang in enumerate(languages)
        ],
        truncated=False,
    )


class FakeGitHub:
    """Stands in for fetch_user / fetch_repos. Values may be data or an exception."""

    def __init__(self, users: dict[str, Any], repo_map: dict[str, Any] | None = None):
        self.users = users
        self.repo_map = repo_map or {}
        self.calls = 0

    def _get(self, table: dict[str, Any], username: str, default: Any) -> Any:
        self.calls += 1
        value = table.get(username.lower(), default)
        if isinstance(value, Exception):
            raise value
        return value

    def fetch_user(self, username: str) -> dict[str, Any]:
        return self._get(self.users, username, UserNotFoundError("User not found."))

    def fetch_repos(self, username: str) -> RepoResult:
        return self._get(self.repo_map, username, repos("Python", "Go"))


@pytest.fixture(autouse=True)
def clear_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


@pytest.fixture
def run_app():
    """Start the app with the API patched; returns (AppTest, fake)."""
    patches = []

    def start(fake: FakeGitHub) -> AppTest:
        for name in ("fetch_user", "fetch_repos"):
            p = patch(f"src.github_client.{name}", side_effect=getattr(fake, name))
            p.start()
            patches.append(p)
        return AppTest.from_file(APP, default_timeout=TIMEOUT).run()

    yield start
    for p in patches:
        p.stop()


def compare(at: AppTest, first: str, second: str) -> AppTest:
    at.text_input(key="compare_first").input(first)
    at.text_input(key="compare_second").input(second)
    return at.button(key="compare_submit").click().run()


def text_of(elements) -> str:
    return " ".join(str(e.value) for e in elements)


def charts(at: AppTest) -> list:
    return at.get("plotly_chart")


# --------------------------------------------------------------------------- #
def test_success_shows_both_users_and_both_charts(run_app):
    fake = FakeGitHub(
        {"alice": profile("alice"), "bob": profile("bob")},
        {"alice": repos("Python", "Go"), "bob": repos("Rust", year=2016)},
    )
    at = compare(run_app(fake), "alice", "bob")

    assert not at.exception
    subheaders = text_of(at.subheader)
    assert "Alice" in subheaders and "Bob" in subheaders
    assert len(charts(at)) == 2
    assert "Unknown" in text_of(at.caption)  # caption explains Unknown is left out
    assert not at.error and not at.warning

    # Results survive an unrelated rerun.
    at.run()
    assert len(charts(at)) == 2


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("", "bob", "first username"),
        ("alice", "", "second username"),
        ("-bad-", "bob", "first username"),
        ("alice", "bad name!", "second username"),
    ],
)
def test_invalid_input_names_the_field_and_makes_no_api_calls(run_app, first, second, expected):
    fake = FakeGitHub({})
    at = compare(run_app(fake), first, second)

    assert expected in text_of(at.warning)
    assert fake.calls == 0
    assert not charts(at)


def test_same_user_twice_ignoring_case_makes_no_api_calls(run_app):
    fake = FakeGitHub({"alice": profile("alice")})
    at = compare(run_app(fake), "Alice", "alice")

    assert "two different users" in text_of(at.warning)
    assert fake.calls == 0


def test_one_user_not_found_keeps_the_other_and_offers_retry(run_app):
    fake = FakeGitHub({"alice": profile("alice")})
    at = compare(run_app(fake), "alice", "ghost")

    assert not at.exception
    assert "Alice" in text_of(at.subheader)
    assert "No GitHub user named **ghost**" in text_of(at.error)
    assert at.button(key="compare_retry_second")
    assert not charts(at)


def test_network_error_for_one_user_keeps_the_other(run_app):
    fake = FakeGitHub({"alice": GitHubNetworkError("down"), "bob": profile("bob")})
    at = compare(run_app(fake), "alice", "bob")

    assert "Bob" in text_of(at.subheader)
    assert "Could not reach GitHub" in text_of(at.error)
    assert at.button(key="compare_retry_first")
    assert not charts(at)


def test_unexpected_error_is_generic_and_logged(run_app, caplog):
    fake = FakeGitHub({"alice": profile("alice"), "bob": ValueError("boom")})
    at = compare(run_app(fake), "alice", "bob")

    assert not at.exception
    assert "unexpected error" in text_of(at.error)
    assert "boom" not in text_of(at.error)
    assert at.button(key="compare_retry_second")
    assert "Unexpected error while loading bob" in caplog.text


def test_rate_limit_shows_reset_time(run_app):
    from datetime import datetime, timedelta, timezone

    reset = datetime.now(timezone.utc) + timedelta(minutes=20)
    fake = FakeGitHub({"alice": profile("alice"), "bob": RateLimitError(reset)})
    at = compare(run_app(fake), "alice", "bob")

    errors = text_of(at.error)
    assert "rate limit" in errors
    assert reset.astimezone().strftime("%H:%M:%S") in errors
    assert "Alice" in text_of(at.subheader)
    assert not charts(at)


def test_user_with_no_repos_shows_zero_metrics_and_valid_charts(run_app):
    empty = profile("bob") | {"public_repos": 0}
    fake = FakeGitHub(
        {"alice": profile("alice"), "bob": empty},
        {"alice": repos("Python"), "bob": RepoResult(repos=[], truncated=False)},
    )
    at = compare(run_app(fake), "alice", "bob")

    assert not at.exception
    assert "No public repositories yet." in text_of(at.caption)
    values = [m.value for m in at.metric]
    assert values.count("0") >= 3  # bob: stars, forks, public repos
    assert "—" in values  # bob: no top language
    assert len(charts(at)) == 2


def test_truncated_user_is_named(run_app):
    big = RepoResult(repos=repos(*["Go"] * 3).repos, truncated=True)
    fake = FakeGitHub(
        {"alice": profile("alice"), "bob": profile("bob")}, {"alice": big}
    )
    at = compare(run_app(fake), "alice", "bob")
    assert "**@alice** has more than 3 repositories" in text_of(at.warning)


def test_both_tabs_hold_the_same_user_without_errors(run_app):
    fake = FakeGitHub({"alice": profile("alice"), "bob": profile("bob")})
    at = run_app(fake)
    at.text_input(key="analyze_username").input("alice")
    at = at.button(key="analyze_submit").click().run()
    at = compare(at, "alice", "bob")

    assert not at.exception
    assert not at.error
    # Analyze: 3 charts, Compare: 2 charts, all rendered together.
    assert len(charts(at)) == 5
    # Profile + repos for alice and bob fetched once each; alice came from cache.
    assert fake.calls == 4


def test_analyze_tab_unchanged_for_invalid_input(run_app):
    fake = FakeGitHub({})
    at = run_app(fake)
    at.text_input(key="analyze_username").input("bad name!")
    at = at.button(key="analyze_submit").click().run()
    assert "valid GitHub username" in text_of(at.warning)
    assert fake.calls == 0
