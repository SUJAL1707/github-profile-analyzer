"""Streamlit display functions. Each renders one section of the page."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd
import streamlit as st

from src import charts, transform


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
                st.link_button("View on GitHub ↗", user["html_url"])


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
        )
    with right:
        st.plotly_chart(
            charts.top_repos_chart(transform.top_repos_by_stars(df)),
            width="stretch",
        )

    per_year = transform.repos_per_year(df)
    if not per_year.empty:
        st.plotly_chart(charts.repos_per_year_chart(per_year), width="stretch")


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


def error_with_retry(message: str) -> bool:
    """Show an error with a Retry button. Returns True when Retry is clicked."""
    st.error(message)
    return st.button("🔄 Retry", type="primary")
