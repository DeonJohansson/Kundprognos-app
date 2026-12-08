"""One visual system for every page: palette, KPI cards, Plotly layout."""
from __future__ import annotations

import html

import streamlit as st

INK = "#1C2B3A"
MUTED = "#5C6B7A"
LINE = "#E4E8EE"
PAPER = "#F4F6F8"
NAVY = "#1F4E79"
BLUE = "#2E6FA8"
GREEN = "#1F7A4D"
RED = "#B42318"
AMBER = "#9A6700"
LAST_YEAR = "#C5CED6"
GOAL = "#1F4E79"

CSS = f"""
<style>
  .stApp {{ background: {PAPER}; }}
  h1 {{ font-weight: 700; letter-spacing: -0.02em; color: {INK}; }}
  [data-testid="stCaptionContainer"] p {{ color: {MUTED}; }}
  section[data-testid="stSidebar"] {{
    background: #FFFFFF;
    border-right: 1px solid {LINE};
  }}
  .on-brand {{ color: {NAVY}; font-weight: 700; font-size: 1.2rem; margin: 0; }}
  .on-card {{
    background: #FFFFFF;
    border: 1px solid {LINE};
    border-radius: 12px;
    padding: 14px 16px 12px;
    min-height: 124px;
    box-shadow: 0 1px 2px rgba(28, 43, 58, 0.04);
  }}
  .on-card.placeholder {{
    background: #F8F6F3;
    border-style: dashed;
    border-color: #E0D5C4;
  }}
  .on-label {{
    font-size: 11px;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: {MUTED};
    font-weight: 650;
  }}
  .on-value {{
    font-size: 26px;
    line-height: 1.15;
    font-weight: 700;
    color: {INK};
    margin: 6px 0 6px;
    font-variant-numeric: tabular-nums;
  }}
  .on-card.placeholder .on-value {{ color: {AMBER}; font-size: 22px; }}
  .on-line {{ font-size: 13px; line-height: 1.35; color: {MUTED}; font-variant-numeric: tabular-nums; }}
  .on-line.up {{ color: {GREEN}; }}
  .on-line.down {{ color: {RED}; }}
  .on-line.flat {{ color: {INK}; }}
  div[data-testid="stDataFrame"] {{ border: 1px solid {LINE}; border-radius: 12px; overflow: hidden; }}
</style>
"""


def inject():
    st.markdown(CSS, unsafe_allow_html=True)


def card(label: str, value: str, lines: list[tuple[str, str]] | None = None, placeholder: bool = False) -> str:
    body = "".join(
        f"<div class='on-line {html.escape(kind)}'>{html.escape(text)}</div>"
        for text, kind in (lines or [])
        if text
    )
    cls = "on-card placeholder" if placeholder else "on-card"
    return (
        f"<div class='{cls}'><div class='on-label'>{html.escape(label)}</div>"
        f"<div class='on-value'>{html.escape(value)}</div>{body}</div>"
    )


def kpi_row(items: list[dict]):
    cols = st.columns(len(items))
    for col, item in zip(cols, items):
        col.markdown(
            card(item["label"], item["value"], item.get("lines"), item.get("placeholder", False)),
            unsafe_allow_html=True,
        )


def chart_layout(title: str, x_title: str, y_title: str, height: int = 380) -> dict:
    return dict(
        title=dict(text=title, font=dict(size=16, color=INK), x=0, xanchor="left"),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="sans-serif", color=INK, size=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        margin=dict(l=16, r=24, t=72, b=16),
        height=height,
        xaxis=dict(title=dict(text=x_title), automargin=True, gridcolor=LINE, zeroline=False),
        yaxis=dict(title=dict(text=y_title), automargin=True, gridcolor=LINE, zeroline=False),
    )


def tone(delta) -> str:
    if delta is None:
        return "flat"
    if delta > 0.05:
        return "up"
    if delta < -0.05:
        return "down"
    return "flat"
