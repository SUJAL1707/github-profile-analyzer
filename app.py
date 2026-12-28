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
from src.github_client import GitHubError, RateLimitError, RepoResult, UserNotFoundError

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
            key="analyze_username",
        )
        submitted = col_button.form_submit_button(
            "Search", type="primary", width="stretch", key="analyze_submit"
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
        if components.error_with_retry(components.error_message(exc)):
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


def analyze_tab() -> None:
    """Single-user flow: search, validation, then results.

    Only ever returns early; never calls st.stop(), so the Compare tab still renders.
    """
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


# ------------------------------- compare ----------------------------------- #
LoadResult = tuple[tuple[dict[str, Any], RepoResult] | None, Exception | None]


def compare_form() -> tuple[str, str] | None:
    """Render the two username inputs. Returns the submitted or remembered pair."""
    with st.form("compare", border=False):
        col_a, col_b, col_button = st.columns([5, 5, 2], vertical_alignment="bottom")
        first = col_a.text_input(
            "First username", placeholder="e.g. torvalds", key="compare_first"
        )
        second = col_b.text_input(
            "Second username", placeholder="e.g. gvanrossum", key="compare_second"
        )
        submitted = col_button.form_submit_button(
            "Compare", type="primary", width="stretch", key="compare_submit"
        )
    if submitted:
        st.session_state["compare_pair"] = (first.strip(), second.strip())
    return st.session_state.get("compare_pair")


def compare_input_error(first: str, second: str) -> str | None:
    """Return a message naming the field with the problem, or None if both are fine."""
    rules = "Usernames use letters, numbers and single hyphens, up to 39 characters."
    for label, value in (("first", first), ("second", second)):
        if not value:
            return f"Please enter the **{label} username**."
        if not github_client.is_valid_username(value):
            return f"The **{label} username** doesn't look like a valid GitHub username. {rules}"
    if first.lower() == second.lower():
        return "Please enter two different users to compare."
    return None


def load_for_compare(username: str) -> LoadResult:
    """Load one user through the shared cache, returning the error instead of raising."""
    try:
        return load_profile(username), None
    except GitHubError as exc:
        logger.warning("GitHub request failed for %s: %s", username, type(exc).__name__)
        return None, exc
    except Exception as exc:  # noqa: BLE001 - never show a traceback
        logger.exception("Unexpected error while loading %s", username)
        return None, exc


def compare_tab() -> None:
    """Two-user flow: form, validation, then both columns and the charts."""
    pair = compare_form()
    if pair is None:
        st.info("Enter two GitHub usernames above and press **Compare**.")
        return
    problem = compare_input_error(*pair)
    if problem:
        st.session_state.pop("compare_pair", None)
        st.warning(problem)
        return

    with st.spinner(f"Fetching @{pair[0]} and @{pair[1]} from GitHub…"):
        results = [load_for_compare(name) for name in pair]

    frames, labels = [], []
    for side, column, name, (data, exc) in zip(
        ("first", "second"), st.columns(2), pair, results
    ):
        with column:
            if exc is not None:
                if components.compare_error(name, exc, side):
                    st.rerun()
                continue
            user, repo_result = data
            df = transform.repos_to_dataframe(repo_result.repos)
            components.compare_profile(user, repo_result, df, side)
            frames.append(df)
            labels.append(f"@{user.get('login', name)}")

    if len(frames) < 2:
        st.info("The comparison charts appear once both users have loaded.")
        return
    st.divider()
    components.compare_charts(frames[0], frames[1], labels[0], labels[1])


def main() -> None:
    """Page flow: header, then the Analyze and Compare tabs."""
    st.title("📊 GitHub Profile Analyzer")
    st.caption("Look up any public GitHub user, or compare two side by side.")

    analyze, compare = st.tabs(["Analyze", "Compare"])
    with analyze:
        analyze_tab()
    with compare:
        compare_tab()


main()
