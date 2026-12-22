"""All communication with the GitHub REST API lives in this module.

Every network failure is translated into one of the custom exceptions below,
so the UI layer never has to know about HTTP status codes or ``requests``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests

API_BASE = "https://api.github.com"
DEFAULT_TIMEOUT = 10  # seconds
PER_PAGE = 100
MAX_PAGES = 3

# GitHub usernames: 1-39 chars, alphanumeric or single hyphens, no leading/trailing hyphen.
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")


# --------------------------------------------------------------------------- #
# Exceptions
# --------------------------------------------------------------------------- #
class GitHubError(Exception):
    """Base class for every error raised by this client."""


class UserNotFoundError(GitHubError):
    """The requested user does not exist (HTTP 404)."""


class RateLimitError(GitHubError):
    """The API rate limit is exhausted."""

    def __init__(self, reset_at: datetime | None) -> None:
        self.reset_at = reset_at
        super().__init__("GitHub API rate limit exceeded.")


class GitHubTimeoutError(GitHubError):
    """The request took longer than the configured timeout."""


class GitHubNetworkError(GitHubError):
    """The API could not be reached (DNS, connection refused, offline...)."""


class GitHubAPIError(GitHubError):
    """Any other unexpected response from the API."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        self.status_code = status_code
        super().__init__(message)


# --------------------------------------------------------------------------- #
# Result type
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class RepoResult:
    """Repositories fetched for a user plus whether the list was cut off."""

    repos: list[dict[str, Any]]
    truncated: bool


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def is_valid_username(username: str) -> bool:
    """Return True if ``username`` matches GitHub's username rules."""
    return bool(USERNAME_PATTERN.match(username or ""))


def _build_headers() -> dict[str, str]:
    """Build request headers, adding the optional token from the environment."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "github-profile-analyzer",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _parse_reset(response: requests.Response) -> datetime | None:
    """Convert the ``x-ratelimit-reset`` header (epoch seconds) to a UTC datetime."""
    raw = response.headers.get("x-ratelimit-reset")
    try:
        return datetime.fromtimestamp(int(raw), tz=timezone.utc) if raw else None
    except (TypeError, ValueError):
        return None


def _get(url: str, params: dict[str, Any] | None = None) -> requests.Response:
    """Perform a GET request and map failures onto custom exceptions."""
    try:
        response = requests.get(
            url, headers=_build_headers(), params=params, timeout=DEFAULT_TIMEOUT
        )
    except requests.Timeout as exc:
        raise GitHubTimeoutError("The request to GitHub timed out.") from exc
    except requests.ConnectionError as exc:
        raise GitHubNetworkError("Could not connect to GitHub.") from exc
    except requests.RequestException as exc:
        raise GitHubAPIError("The request to GitHub failed.") from exc

    if response.status_code == 200:
        return response
    if response.status_code == 404:
        raise UserNotFoundError("User not found.")
    if (
        response.status_code in (403, 429)
        and response.headers.get("x-ratelimit-remaining") == "0"
    ):
        raise RateLimitError(_parse_reset(response))
    if response.status_code == 401:
        raise GitHubAPIError(
            "GitHub rejected the token. Check your GITHUB_TOKEN.", 401
        )
    raise GitHubAPIError(
        f"GitHub returned an unexpected status ({response.status_code}).",
        response.status_code,
    )


def _parse_json(response: requests.Response) -> Any:
    """Decode a JSON body, raising GitHubAPIError if it is malformed."""
    try:
        return response.json()
    except ValueError as exc:
        raise GitHubAPIError("GitHub returned an invalid response.") from exc


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def fetch_user(username: str) -> dict[str, Any]:
    """Fetch the public profile of ``username``."""
    data = _parse_json(_get(f"{API_BASE}/users/{username}"))
    if not isinstance(data, dict):
        raise GitHubAPIError("GitHub returned an unexpected profile format.")
    return data


def fetch_repos(username: str, max_pages: int = MAX_PAGES) -> RepoResult:
    """Fetch public repos of ``username``, following pagination up to ``max_pages``.

    ``truncated`` is True when GitHub reports more pages than were fetched.
    """
    url: str | None = f"{API_BASE}/users/{username}/repos"
    params: dict[str, Any] | None = {"per_page": PER_PAGE, "sort": "updated"}
    repos: list[dict[str, Any]] = []
    pages = 0

    while url and pages < max_pages:
        response = _get(url, params)
        page = _parse_json(response)
        if not isinstance(page, list):
            raise GitHubAPIError("GitHub returned an unexpected repository format.")
        repos.extend(page)
        pages += 1
        # The "next" link already contains the query string, so drop params.
        url = response.links.get("next", {}).get("url")
        params = None

    return RepoResult(repos=repos, truncated=url is not None)
