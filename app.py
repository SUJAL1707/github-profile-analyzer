"""GitHub Profile Analyzer - Streamlit entry point.

This file only handles page layout and flow. API calls live in
src/github_client.py, data shaping in src/transform.py and UI pieces in
src/components.py.
"""

from __future__ import annotations

import logging
from typing import Any

import streamlit as st

from src import components, github_client, transform
from src.github_client import (
    GitHubError,
    GitHubNetworkError,
    GitHubTimeoutError,
    RateLimitError,
    RepoResult,
    UserNotFoundError,
)

CACHE_TTL_SECONDS = 600  # 10 minutes

logger = logging.getLogger(__name__)

st.set_page_config(page_title="GitHub Profile Analyzer", page_icon="📊", layout="wide")


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def load_profile(username: str) -> tuple[dict[str, Any], RepoResult]:
    """Fetch profile and repos together, cached for 10 minutes.

    Exceptions are not cached, so a retry after an error hits the API again.
    """
    return github_client.fetch_user(username), github_client.fetch_repos(username)


def search_form() -> str | None:
    """Render the username input. Returns the submitted username, if any."""
    with st.form("search", border=False):
        col_input, col_button = st.columns([5, 1], vertical_alignment="bottom")
        username = col_input.text_input(
            "GitHub username",
            placeholder="e.g. torvalds",
            value=st.session_state.get("username", ""),
        )
        submitted = col_button.form_submit_button(
            "Search", type="primary", width="stretch"
        )
    if submitted:
        st.session_state["username"] = username.strip()
        return st.session_state["username"]
    return st.session_state.get("active")


def render_results(username: str) -> None:
    """Fetch data for ``username`` and render the dashboard or an error state."""
    try:
        with st.spinner(f"Fetching @{username} from GitHub…"):
            user, repo_result = load_profile(username)
    except UserNotFoundError:
        st.warning(f"🔍 No GitHub user named **{username}** was found. Check the spelling.")
        return
    except RateLimitError as exc:
        components.rate_limit_message(exc.reset_at)
        return
    except GitHubError as exc:  # timeout, network failure or any other API error
        logger.warning("GitHub request failed for %s: %s", username, type(exc).__name__)
        if isinstance(exc, GitHubTimeoutError):
            msg = "⌛ GitHub took too long to respond."
        elif isinstance(exc, GitHubNetworkError):
            msg = "📡 Could not reach GitHub. Check your internet connection."
        else:
            msg = f"⚠️ Something went wrong talking to GitHub: {exc}"
        if components.error_with_retry(msg):
            st.rerun()
        return
    except Exception:  # noqa: BLE001 - last line of defence, never show a traceback
        logger.exception("Unexpected error while loading %s", username)
        if components.error_with_retry("⚠️ An unexpected error occurred."):
            st.rerun()
        return

    components.profile_card(user)

    df = transform.repos_to_dataframe(repo_result.repos)
    if df.empty:
        components.empty_repos_message()
        return

    if repo_result.truncated:
        components.truncated_warning(len(df))

    st.divider()
    components.metrics_row(transform.compute_metrics(df))
    components.charts_section(df)
    st.divider()
    components.repo_table(df, user.get("login", username))


def main() -> None:
    """Page flow: header, search, validation, then results."""
    st.title("📊 GitHub Profile Analyzer")
    st.caption("Look up any public GitHub user to explore their profile and repositories.")

    username = search_form()

    if username is None:
        st.info("Enter a GitHub username above and press **Search** to get started.")
        return
    if not username:
        st.session_state.pop("active", None)
        st.warning("Please enter a username.")
        return
    if not github_client.is_valid_username(username):
        st.session_state.pop("active", None)
        st.warning(
            "That doesn't look like a valid GitHub username. Usernames use letters, "
            "numbers and single hyphens, up to 39 characters."
        )
        return

    st.session_state["active"] = username
    render_results(username)


main()
