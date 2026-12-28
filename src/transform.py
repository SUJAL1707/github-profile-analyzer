"""Pure pandas functions that clean and aggregate repository data.

Nothing here touches the network or Streamlit, which keeps it easy to test.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

UNKNOWN_LANGUAGE = "Unknown"

# Raw API field -> column name used throughout the app.
COLUMNS: dict[str, str] = {
    "name": "Name",
    "description": "Description",
    "language": "Language",
    "stargazers_count": "Stars",
    "forks_count": "Forks",
    "fork": "Is Fork",
    "created_at": "Created",
    "updated_at": "Updated",
    "html_url": "URL",
}


@dataclass(frozen=True)
class RepoMetrics:
    """Headline numbers shown above the charts."""

    total_stars: int
    total_forks: int
    top_language: str
    original_count: int
    fork_count: int


def repos_to_dataframe(repos: list[dict[str, Any]]) -> pd.DataFrame:
    """Convert raw repo dicts into a clean, typed DataFrame.

    Missing languages become "Unknown", missing descriptions become "",
    counts become ints and timestamps become timezone-aware datetimes.
    An empty input returns an empty DataFrame with the expected columns.
    """
    df = pd.DataFrame(repos).reindex(columns=list(COLUMNS)).rename(columns=COLUMNS)

    df["Name"] = df["Name"].fillna("").astype(str)
    df["Description"] = df["Description"].fillna("").astype(str)
    df["Language"] = df["Language"].fillna(UNKNOWN_LANGUAGE).astype(str)
    df["URL"] = df["URL"].fillna("").astype(str)
    for col in ("Stars", "Forks"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    df["Is Fork"] = df["Is Fork"].map(lambda v: v is True).astype(bool)
    for col in ("Created", "Updated"):
        df[col] = pd.to_datetime(df[col], errors="coerce", utc=True)
    return df


def compute_metrics(df: pd.DataFrame) -> RepoMetrics:
    """Compute totals, the most used language and the original/fork split.

    "Unknown" is ignored when picking the top language unless it is the only one.
    """
    known = df.loc[df["Language"] != UNKNOWN_LANGUAGE, "Language"]
    if not known.empty:
        top_language = known.value_counts().idxmax()
    else:
        top_language = UNKNOWN_LANGUAGE if not df.empty else "—"

    fork_count = int(df["Is Fork"].sum())
    return RepoMetrics(
        total_stars=int(df["Stars"].sum()),
        total_forks=int(df["Forks"].sum()),
        top_language=top_language,
        original_count=len(df) - fork_count,
        fork_count=fork_count,
    )


def language_counts(df: pd.DataFrame) -> pd.DataFrame:
    """Return repo counts per primary language, most common first."""
    counts = df["Language"].value_counts().rename_axis("Language").reset_index(name="Repos")
    return counts.sort_values(["Repos", "Language"], ascending=[False, True]).reset_index(
        drop=True
    )


def top_repos_by_stars(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Return the ``n`` most-starred repos (name and star count)."""
    return (
        df.sort_values(["Stars", "Name"], ascending=[False, True])
        .head(n)[["Name", "Stars"]]
        .reset_index(drop=True)
    )


def repos_per_year(df: pd.DataFrame) -> pd.DataFrame:
    """Return how many repos were created in each year, oldest first."""
    years = df["Created"].dropna().dt.year
    counts = years.value_counts().sort_index()
    return pd.DataFrame({"Year": counts.index.astype(int), "Repos": counts.values})


def filter_repos(
    df: pd.DataFrame,
    languages: list[str] | None = None,
    hide_forks: bool = False,
    sort_by: str = "Stars",
    ascending: bool = False,
) -> pd.DataFrame:
    """Filter by language and fork status, then sort by ``sort_by``."""
    out = df
    if languages:
        out = out[out["Language"].isin(languages)]
    if hide_forks:
        out = out[~out["Is Fork"]]
    if sort_by in out.columns:
        out = out.sort_values(sort_by, ascending=ascending, kind="stable")
    return out.reset_index(drop=True)


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Serialise a DataFrame to UTF-8 CSV bytes for download."""
    return df.to_csv(index=False).encode("utf-8")


# ------------------------------ comparison --------------------------------- #
# Column names used by the comparison frames. Fixed names rather than usernames,
# because a username could clash with "Language" or "Year".
FIRST = "first"
SECOND = "second"


def compare_languages(
    df_a: pd.DataFrame, df_b: pd.DataFrame, top_n: int = 8
) -> pd.DataFrame:
    """Repo counts per language for two users, side by side.

    Keeps the ``top_n`` languages by combined count, excluding "Unknown".
    Returns columns Language, first, second (0 where a user has none),
    most common first. Empty when neither user has a known language.
    """
    def counts(df: pd.DataFrame) -> pd.Series:
        return language_counts(df).set_index("Language")["Repos"]

    combined = pd.concat({FIRST: counts(df_a), SECOND: counts(df_b)}, axis=1)
    combined = combined.drop(index=UNKNOWN_LANGUAGE, errors="ignore")
    combined = combined.fillna(0).astype(int).rename_axis("Language").reset_index()
    if combined.empty:
        return pd.DataFrame({"Language": [], FIRST: [], SECOND: []}).astype(
            {FIRST: int, SECOND: int}
        )
    combined["_total"] = combined[FIRST] + combined[SECOND]
    combined = combined.sort_values(["_total", "Language"], ascending=[False, True])
    return combined.drop(columns="_total").head(top_n).reset_index(drop=True)


def compare_years(df_a: pd.DataFrame, df_b: pd.DataFrame) -> pd.DataFrame:
    """Repos created per year for two users on one shared, gap-free year axis.

    Covers every year from the earliest to the latest across both users, with
    0 for years in which a user created nothing. Returns columns Year, first,
    second; empty when neither user has a dated repo.
    """
    def counts(df: pd.DataFrame) -> pd.Series:
        return repos_per_year(df).set_index("Year")["Repos"]

    a, b = counts(df_a), counts(df_b)
    years = a.index.union(b.index)
    if years.empty:
        return pd.DataFrame({"Year": [], FIRST: [], SECOND: []}).astype(int)
    full = pd.RangeIndex(int(years.min()), int(years.max()) + 1, name="Year")
    return pd.DataFrame(
        {
            "Year": full,
            FIRST: a.reindex(full, fill_value=0).astype(int).values,
            SECOND: b.reindex(full, fill_value=0).astype(int).values,
        }
    )
