"""Streamlit display functions. Each renders one section of the page."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd
import streamlit as st

from src import charts, transform
from src.github_client import (
    GitHubError,
    GitHubNetworkError,
    GitHubTimeoutError,
    RateLimitError,
    RepoResult,
    UserNotFoundError,
)


def _fmt(n: int | None) -> str:
    """Format a count with thousands separators."""
    return f"{n or 0:,}"


def profile_card(user: dict[str, Any]) -> None:
    """Show avatar, name, bio, follower/repo counts and a link to GitHub."""
    with st.container(border=True):
        left, right = st.columns([1, 4], vertical_alignment="center")
        with left:
            if user.get("avatar_url"):
                st.image(user["avatar_url"], width=140)
        with right:
            login = user.get("login", "")
            st.subheader(user.get("name") or login)
            st.caption(f"@{login}")
            st.write(user.get("bio") or "_No bio provided._")

            details = [
                f"📍 {user['location']}" if user.get("location") else None,
                f"🏢 {user['company']}" if user.get("company") else None,
            ]
            details = [d for d in details if d]
            if details:
                st.caption("  ·  ".join(details))

            c1, c2, c3 = st.columns(3)
            c1.metric("Followers", _fmt(user.get("followers")))
            c2.metric("Following", _fmt(user.get("following")))
            c3.metric("Public repos", _fmt(user.get("public_repos")))
            if user.get("html_url"):
                st.link_button(
                    "View on GitHub ↗", user["html_url"], key="analyze_github_link"
                )


def metrics_row(metrics: transform.RepoMetrics) -> None:
    """Show headline repository metrics."""
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total stars", _fmt(metrics.total_stars))
    c2.metric("Total forks", _fmt(metrics.total_forks))
    c3.metric("Most used language", metrics.top_language)
    c4.metric("Original / forked", f"{metrics.original_count} / {metrics.fork_count}")


def charts_section(df: pd.DataFrame) -> None:
    """Render the three charts in a responsive grid."""
    left, right = st.columns(2)
    with left:
        st.plotly_chart(
            charts.language_chart(transform.language_counts(df)),
            width="stretch",
            key="analyze_language_chart",
        )
    with right:
        st.plotly_chart(
            charts.top_repos_chart(transform.top_repos_by_stars(df)),
            width="stretch",
            key="analyze_top_repos_chart",
        )

    per_year = transform.repos_per_year(df)
    if not per_year.empty:
        st.plotly_chart(
            charts.repos_per_year_chart(per_year),
            width="stretch",
            key="analyze_years_chart",
        )


SORT_OPTIONS: dict[str, tuple[str, bool]] = {
    "Stars (high → low)": ("Stars", False),
    "Forks (high → low)": ("Forks", False),
    "Recently updated": ("Updated", False),
    "Newest created": ("Created", False),
    "Oldest created": ("Created", True),
    "Name (A → Z)": ("Name", True),
}


def repo_table(df: pd.DataFrame, username: str) -> None:
    """Show the filterable, sortable repo table with a CSV download button."""
    st.subheader("Repositories")

    languages = sorted(df["Language"].unique())
    f1, f2, f3 = st.columns([3, 2, 1], vertical_alignment="bottom")
    selected = f1.multiselect(
        "Language", languages, placeholder="All languages", key="lang_filter"
    )
    sort_label = f2.selectbox("Sort by", list(SORT_OPTIONS), key="sort_by")
    hide_forks = f3.toggle("Hide forks", key="hide_forks")

    sort_by, ascending = SORT_OPTIONS[sort_label]
    view = transform.filter_repos(df, selected, hide_forks, sort_by, ascending)

    st.caption(f"Showing {len(view)} of {len(df)} repositories")
    if view.empty:
        st.info("No repositories match these filters.")
        return

    st.dataframe(
        view,
        hide_index=True,
        width="stretch",
        column_order=[
            "Name", "Language", "Stars", "Forks", "Is Fork",
            "Updated", "Created", "Description", "URL",
        ],
        column_config={
            "Name": st.column_config.TextColumn(width="medium"),
            "Stars": st.column_config.NumberColumn(format="%d ⭐"),
            "Forks": st.column_config.NumberColumn(format="%d"),
            "Is Fork": st.column_config.CheckboxColumn("Fork"),
            "Created": st.column_config.DateColumn(format="YYYY-MM-DD"),
            "Updated": st.column_config.DateColumn(format="YYYY-MM-DD"),
            "Description": st.column_config.TextColumn(width="large"),
            "URL": st.column_config.LinkColumn("Link", display_text="Open ↗"),
        },
    )

    st.download_button(
        "⬇ Download CSV",
        data=transform.to_csv_bytes(view),
        file_name=f"{username}_repos.csv",
        mime="text/csv",
        key="analyze_download_csv",
    )


# ------------------------------- states ------------------------------------ #
def empty_repos_message() -> None:
    """Shown when the user has no public repositories."""
    st.info("This user has no public repositories yet, so there is nothing to chart.")


def truncated_warning(count: int) -> None:
    """Shown when pagination stopped before the last page."""
    st.warning(
        f"This user has more repositories than we fetch. "
        f"Showing the {count} most recently updated."
    )


def rate_limit_message(reset_at: datetime | None) -> None:
    """Explain the rate limit and when it resets."""
    if reset_at:
        local = reset_at.astimezone()
        minutes = max(0, int((reset_at - datetime.now(timezone.utc)).total_seconds() // 60))
        when = f"at **{local:%H:%M:%S %Z}** (in about {minutes} min)"
    else:
        when = "shortly"
    st.error(
        f"⏳ GitHub API rate limit reached. It resets {when}.\n\n"
        "Tip: set a `GITHUB_TOKEN` environment variable to raise the limit "
        "from 60 to 5,000 requests per hour."
    )


def error_message(exc: Exception) -> str:
    """User-facing text for a timeout, network failure or other API error."""
    if isinstance(exc, GitHubTimeoutError):
        return "⌛ GitHub took too long to respond."
    if isinstance(exc, GitHubNetworkError):
        return "📡 Could not reach GitHub. Check your internet connection."
    if isinstance(exc, GitHubError):
        return f"⚠️ Something went wrong talking to GitHub: {exc}"
    return "⚠️ An unexpected error occurred."


def error_with_retry(message: str, key: str = "analyze_retry") -> bool:
    """Show an error with a Retry button. Returns True when Retry is clicked."""
    st.error(message)
    return st.button("🔄 Retry", type="primary", key=key)


# ------------------------------ comparison --------------------------------- #
def compare_profile(
    user: dict[str, Any], repo_result: RepoResult, df: pd.DataFrame, side: str
) -> None:
    """One user's column in the comparison: compact profile plus metrics.

    ``side`` ("first" or "second") keeps widget keys unique per column.
    """
    login = user.get("login", "")
    with st.container(border=True):
        left, right = st.columns([1, 3], vertical_alignment="center")
        with left:
            if user.get("avatar_url"):
                st.image(user["avatar_url"], width=96)
        with right:
            st.subheader(user.get("name") or login)
            st.caption(f"@{login}  ·  {_fmt(user.get('followers'))} followers")
            if user.get("html_url"):
                st.link_button(
                    "View on GitHub ↗", user["html_url"], key=f"compare_github_link_{side}"
                )

        metrics = transform.compute_metrics(df)
        c1, c2 = st.columns(2)
        c1.metric("Total stars", _fmt(metrics.total_stars))
        c2.metric("Total forks", _fmt(metrics.total_forks))
        c3, c4 = st.columns(2)
        c3.metric("Public repos", _fmt(user.get("public_repos")))
        c4.metric("Most used language", metrics.top_language)

        if df.empty:
            st.caption("No public repositories yet.")
        if repo_result.truncated:
            st.warning(
                f"**@{login}** has more than {len(df)} repositories. Only the {len(df)} "
                f"most recently updated were counted, so the totals for @{login} may be "
                "too low."
            )


def compare_error(username: str, exc: Exception, side: str) -> bool:
    """Show why one user failed to load, with a Retry button.

    Returns True when Retry is clicked.
    """
    st.markdown(f"**@{username}**")
    if isinstance(exc, UserNotFoundError):
        message = f"🔍 No GitHub user named **{username}** was found. Check the spelling."
    elif isinstance(exc, RateLimitError):
        rate_limit_message(exc.reset_at)
        return st.button("🔄 Retry", type="primary", key=f"compare_retry_{side}")
    else:
        message = error_message(exc)
    return error_with_retry(message, key=f"compare_retry_{side}")


def compare_charts(
    df_a: pd.DataFrame, df_b: pd.DataFrame, label_a: str, label_b: str
) -> None:
    """Draw the two comparison charts, skipping any that would be empty."""
    languages = transform.compare_languages(df_a, df_b)
    years = transform.compare_years(df_a, df_b)
    if languages.empty and years.empty:
        st.info("Neither user has public repositories, so there is nothing to compare.")
        return

    if not languages.empty:
        st.plotly_chart(
            charts.compare_language_chart(languages, label_a, label_b),
            width="stretch",
            key="compare_language_chart",
        )
        st.caption(
            "Top 8 languages across both users. Repos with no detected language "
            "(\"Unknown\") are left out."
        )
    if not years.empty:
        st.plotly_chart(
            charts.compare_years_chart(years, label_a, label_b),
            width="stretch",
            key="compare_years_chart",
        )
