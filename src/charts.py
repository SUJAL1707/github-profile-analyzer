"""Functions that turn aggregated DataFrames into Plotly figures.

Each chart shows a single series, so it uses one accent colour and no legend;
the chart title names what is plotted. Backgrounds are transparent so the
figures follow Streamlit's light or dark theme.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

ACCENT = "#2a78d6"
GRID = "rgba(128, 128, 128, 0.18)"
FONT = "Inter, system-ui, -apple-system, Segoe UI, sans-serif"


def _style(fig: go.Figure, title: str, height: int = 360) -> go.Figure:
    """Apply the shared, minimal layout used by every chart."""
    fig.update_layout(
        title={"text": title, "x": 0, "xanchor": "left", "font": {"size": 16}},
        height=height,
        margin={"l": 8, "r": 16, "t": 48, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": FONT, "size": 13},
        showlegend=False,
        bargap=0.25,
        hoverlabel={"font": {"family": FONT}},
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=GRID)
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    return fig


def _bar_marker() -> dict:
    """Marker style shared by all bar charts."""
    return {"color": ACCENT, "line": {"width": 0}, "cornerradius": 4}


def language_chart(counts: pd.DataFrame, max_languages: int = 10) -> go.Figure:
    """Horizontal bar chart of repos per primary language.

    Languages beyond ``max_languages`` are folded into "Other".
    """
    data = counts.copy()
    if len(data) > max_languages:
        head = data.head(max_languages - 1)
        other = pd.DataFrame(
            {"Language": ["Other"], "Repos": [data["Repos"].iloc[max_languages - 1 :].sum()]}
        )
        data = pd.concat([head, other], ignore_index=True)

    fig = go.Figure(
        go.Bar(
            x=data["Repos"],
            y=data["Language"],
            orientation="h",
            marker=_bar_marker(),
            hovertemplate="<b>%{y}</b><br>%{x} repos<extra></extra>",
        )
    )
    fig = _style(fig, "Repos by primary language", height=max(260, 34 * len(data) + 80))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=True, gridcolor=GRID, dtick=_nice_dtick(data["Repos"].max()))
    return fig


def top_repos_chart(top: pd.DataFrame) -> go.Figure:
    """Horizontal bar chart of the most-starred repositories."""
    fig = go.Figure(
        go.Bar(
            x=top["Stars"],
            y=top["Name"],
            orientation="h",
            marker=_bar_marker(),
            hovertemplate="<b>%{y}</b><br>%{x:,} stars<extra></extra>",
        )
    )
    fig = _style(fig, f"Top {len(top)} repos by stars", height=max(260, 34 * len(top) + 80))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=True, gridcolor=GRID, rangemode="tozero")
    return fig


def repos_per_year_chart(per_year: pd.DataFrame) -> go.Figure:
    """Column chart of how many repos were created each year."""
    fig = go.Figure(
        go.Bar(
            x=per_year["Year"].astype(str),
            y=per_year["Repos"],
            marker=_bar_marker(),
            hovertemplate="<b>%{x}</b><br>%{y} repos created<extra></extra>",
        )
    )
    fig = _style(fig, "Repos created per year")
    fig.update_xaxes(type="category")
    fig.update_yaxes(rangemode="tozero", dtick=_nice_dtick(per_year["Repos"].max()))
    return fig


def _nice_dtick(max_value: int | float) -> int | None:
    """Use whole-number ticks for small counts; let Plotly decide otherwise."""
    return 1 if max_value and max_value <= 6 else None
