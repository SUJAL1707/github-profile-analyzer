"""Tests for src.transform."""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

from src import transform as tf


def repo(**overrides: Any) -> dict[str, Any]:
    """Build a minimal raw repo dict as returned by the GitHub API."""
    base: dict[str, Any] = {
        "name": "repo",
        "description": "desc",
        "language": "Python",
        "stargazers_count": 0,
        "forks_count": 0,
        "fork": False,
        "created_at": "2020-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
        "html_url": "https://github.com/u/repo",
    }
    base.update(overrides)
    return base


@pytest.fixture
def sample_df() -> pd.DataFrame:
    return tf.repos_to_dataframe(
        [
            repo(name="alpha", language="Python", stargazers_count=50, forks_count=5,
                 created_at="2019-03-01T00:00:00Z"),
            repo(name="beta", language="Python", stargazers_count=10, forks_count=1,
                 created_at="2020-05-01T00:00:00Z"),
            repo(name="gamma", language="Go", stargazers_count=30, forks_count=2,
                 fork=True, created_at="2020-07-01T00:00:00Z"),
            repo(name="delta", language=None, description=None, stargazers_count=0,
                 created_at="2021-01-01T00:00:00Z"),
        ]
    )


# --------------------------- repos_to_dataframe ---------------------------- #
def test_dataframe_columns_and_types(sample_df: pd.DataFrame) -> None:
    assert list(sample_df.columns) == list(tf.COLUMNS.values())
    assert sample_df["Stars"].dtype == int
    assert sample_df["Is Fork"].dtype == bool
    assert str(sample_df["Created"].dtype).startswith("datetime64")


def test_null_language_and_description(sample_df: pd.DataFrame) -> None:
    delta = sample_df[sample_df["Name"] == "delta"].iloc[0]
    assert delta["Language"] == tf.UNKNOWN_LANGUAGE
    assert delta["Description"] == ""


def test_missing_fields_are_tolerated() -> None:
    df = tf.repos_to_dataframe([{"name": "bare"}])
    row = df.iloc[0]
    assert row["Stars"] == 0 and row["Language"] == tf.UNKNOWN_LANGUAGE
    assert not row["Is Fork"]
    assert pd.isna(row["Created"])


def test_empty_repo_list() -> None:
    df = tf.repos_to_dataframe([])
    assert df.empty
    assert list(df.columns) == list(tf.COLUMNS.values())
    metrics = tf.compute_metrics(df)
    assert metrics == tf.RepoMetrics(0, 0, "—", 0, 0)
    assert tf.language_counts(df).empty
    assert tf.top_repos_by_stars(df).empty
    assert tf.repos_per_year(df).empty
    assert tf.filter_repos(df, ["Python"], hide_forks=True).empty


# ------------------------------ metrics ------------------------------------ #
def test_compute_metrics(sample_df: pd.DataFrame) -> None:
    m = tf.compute_metrics(sample_df)
    assert m.total_stars == 90
    assert m.total_forks == 8
    assert m.top_language == "Python"
    assert m.original_count == 3
    assert m.fork_count == 1


def test_top_language_ignores_unknown() -> None:
    df = tf.repos_to_dataframe(
        [repo(language=None), repo(language=None), repo(language="Rust")]
    )
    assert tf.compute_metrics(df).top_language == "Rust"


def test_top_language_all_unknown() -> None:
    df = tf.repos_to_dataframe([repo(language=None)])
    assert tf.compute_metrics(df).top_language == tf.UNKNOWN_LANGUAGE


# ---------------------------- aggregations --------------------------------- #
def test_language_counts(sample_df: pd.DataFrame) -> None:
    counts = tf.language_counts(sample_df)
    assert counts.iloc[0].to_dict() == {"Language": "Python", "Repos": 2}
    assert set(counts["Language"]) == {"Python", "Go", tf.UNKNOWN_LANGUAGE}


def test_top_repos_by_stars(sample_df: pd.DataFrame) -> None:
    top = tf.top_repos_by_stars(sample_df, n=2)
    assert top["Name"].tolist() == ["alpha", "gamma"]


def test_top_repos_limits_to_ten() -> None:
    df = tf.repos_to_dataframe([repo(name=f"r{i}", stargazers_count=i) for i in range(15)])
    assert len(tf.top_repos_by_stars(df)) == 10


def test_repos_per_year(sample_df: pd.DataFrame) -> None:
    per_year = tf.repos_per_year(sample_df)
    assert per_year.to_dict("list") == {"Year": [2019, 2020, 2021], "Repos": [1, 2, 1]}


# ------------------------------ filtering ---------------------------------- #
def test_filter_by_language(sample_df: pd.DataFrame) -> None:
    out = tf.filter_repos(sample_df, languages=["Go"])
    assert out["Name"].tolist() == ["gamma"]


def test_hide_forks(sample_df: pd.DataFrame) -> None:
    out = tf.filter_repos(sample_df, hide_forks=True)
    assert "gamma" not in out["Name"].tolist()
    assert len(out) == 3


def test_sorting(sample_df: pd.DataFrame) -> None:
    desc = tf.filter_repos(sample_df, sort_by="Stars", ascending=False)
    assert desc["Name"].tolist()[0] == "alpha"
    asc = tf.filter_repos(sample_df, sort_by="Name", ascending=True)
    assert asc["Name"].tolist() == ["alpha", "beta", "delta", "gamma"]


def test_csv_bytes(sample_df: pd.DataFrame) -> None:
    csv = tf.to_csv_bytes(sample_df).decode("utf-8")
    assert csv.splitlines()[0].startswith("Name,Description,Language")
    assert "alpha" in csv


# ------------------------------ comparison --------------------------------- #
def frame(*repos: dict[str, Any]) -> pd.DataFrame:
    return tf.repos_to_dataframe(list(repos))


EMPTY = []


class TestCompareLanguages:
    def test_different_languages_get_zero_for_the_other_user(self):
        a = frame(repo(language="Python"), repo(language="Python"))
        b = frame(repo(language="Rust"))
        out = tf.compare_languages(a, b)
        assert out.to_dict("records") == [
            {"Language": "Python", "first": 2, "second": 0},
            {"Language": "Rust", "first": 0, "second": 1},
        ]

    def test_ranked_by_combined_count_and_capped_at_top_n(self):
        a = frame(*[repo(language=f"L{i}") for i in range(10)], repo(language="Go"))
        b = frame(repo(language="Go"))
        out = tf.compare_languages(a, b, top_n=8)
        assert len(out) == 8
        assert out.iloc[0].to_dict() == {"Language": "Go", "first": 1, "second": 1}

    def test_unknown_never_takes_a_top_place(self):
        a = frame(*[repo(language=None) for _ in range(5)], repo(language="C"))
        b = frame(repo(language=None))
        out = tf.compare_languages(a, b)
        assert list(out["Language"]) == ["C"]

    def test_one_empty_user(self):
        out = tf.compare_languages(frame(repo(language="Go")), frame(*EMPTY))
        assert out.to_dict("records") == [{"Language": "Go", "first": 1, "second": 0}]

    def test_both_empty(self):
        out = tf.compare_languages(frame(*EMPTY), frame(*EMPTY))
        assert out.empty
        assert list(out.columns) == ["Language", "first", "second"]

    def test_only_null_languages_gives_empty_frame(self):
        out = tf.compare_languages(frame(repo(language=None)), frame(repo(language=None)))
        assert out.empty


class TestCompareYears:
    def test_different_years_on_shared_axis(self):
        a = frame(repo(created_at="2019-05-01T00:00:00Z"))
        b = frame(repo(created_at="2020-05-01T00:00:00Z"), repo(created_at="2020-06-01T00:00:00Z"))
        out = tf.compare_years(a, b)
        assert out.to_dict("records") == [
            {"Year": 2019, "first": 1, "second": 0},
            {"Year": 2020, "first": 0, "second": 2},
        ]

    def test_missing_years_filled_with_zero(self):
        a = frame(repo(created_at="2015-01-01T00:00:00Z"))
        b = frame(repo(created_at="2018-01-01T00:00:00Z"))
        out = tf.compare_years(a, b)
        assert list(out["Year"]) == [2015, 2016, 2017, 2018]
        assert list(out["first"]) == [1, 0, 0, 0]
        assert list(out["second"]) == [0, 0, 0, 1]

    def test_one_empty_user(self):
        out = tf.compare_years(frame(*EMPTY), frame(repo(created_at="2021-01-01T00:00:00Z")))
        assert out.to_dict("records") == [{"Year": 2021, "first": 0, "second": 1}]

    def test_both_empty(self):
        out = tf.compare_years(frame(*EMPTY), frame(*EMPTY))
        assert out.empty
        assert list(out.columns) == ["Year", "first", "second"]

    def test_null_languages_do_not_affect_years(self):
        a = frame(repo(language=None, created_at="2022-01-01T00:00:00Z"))
        out = tf.compare_years(a, frame(*EMPTY))
        assert out.to_dict("records") == [{"Year": 2022, "first": 1, "second": 0}]
