"""Pipeline and Strety activity, drawn with Plotly. Swedish UI.

/salesforce stays the path so the existing Salesforce callback still lands here.
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import plotly.graph_objects as go
import streamlit as st

from views import theme
from views.logic import (
    classify_stage,
    is_pipeline_excluded,
    kr_int,
    opportunity_bucket,
    pct,
    person_matches,
    scaled_targets,
    sek,
    visits_per_week,
)
from views.repo_io import load_config, salesperson_names
from views.sf_client import (
    activity_counts,
    build_authorize_url,
    connection,
    exchange_code,
    load_crm,
    sample_mode,
)

theme.inject()

if "code" in st.query_params:
    try:
        exchange_code(st.query_params["code"], st.query_params.get("state", ""))
        st.query_params.clear()
        st.success("Ansluten till Salesforce.")
        time.sleep(0.5)
        st.rerun()
    except Exception as exc:
        st.error("Inloggningen misslyckades.")
        st.caption(str(exc))
        st.stop()

today = dt.date.today()
selected = st.session_state.get("salesperson") or "Alla"
if is_pipeline_excluded(selected):
    selected = "Alla"
names = salesperson_names()

st.title("Pipeline och aktivitet")
st.caption("Salesforce · FAS 0–3 är öppen pipeline · FAS 4 är vunnet · Closed Lost är förlorat · Inactive räknas inte")

if sample_mode():
    st.warning("Exempeldata — siffrorna på den här sidan är inte hämtade från Salesforce. De finns bara för att visa layouten.")

status_now = connection()
if status_now == "connect":
    st.info("Salesforce är inte anslutet ännu.")
    try:
        st.link_button("Anslut till Salesforce", build_authorize_url())
    except Exception:
        st.error("SALESFORCE_CONSUMER_KEY saknas i Secrets.")
    st.stop()

opps, tasks, visits, status = load_crm(today)
if status == "offline":
    st.info("Salesforce är inte anslutet i den här miljön, så pipeline och aktiviteter visas inte.")
    st.stop()
if status not in ("live", "sample"):
    st.error("Kunde inte hämta Salesforce.")
    st.caption(status)
    try:
        st.link_button("Anslut igen", build_authorize_url())
    except Exception:
        pass
    st.stop()

if st.button("Uppdatera från Salesforce"):
    from views.sf_client import _live_bundle
    _live_bundle.clear()
    st.rerun()


def keep(owner: str) -> bool:
    if is_pipeline_excluded(owner):
        return False
    return person_matches(owner, selected)


open_rows = [r for r in opps if opportunity_bucket(r.get("StageName"), r.get("IsClosed"), r.get("IsWon")) == "open" and keep(r.get("OwnerName"))]
won_rows = []
lost_rows = []
inactive_n = 0
for r in opps:
    if not keep(r.get("OwnerName")):
        continue
    bucket = opportunity_bucket(r.get("StageName"), r.get("IsClosed"), r.get("IsWon"))
    close = str(r.get("CloseDate") or "")
    if bucket == "inactive":
        inactive_n += 1
    elif bucket == "won" and close[:4] == str(today.year):
        won_rows.append(r)
    elif bucket == "lost" and close[:4] == str(today.year):
        lost_rows.append(r)

open_amount = sum(float(r.get("Amount") or 0) for r in open_rows)
probs = [r.get("Probability") for r in open_rows]
known = [p for p in probs if p is not None]
missing_prob = len(probs) - len(known)
if not open_rows or not known:
    weighted = None
else:
    weighted = sum(float(r.get("Amount") or 0) * float(r.get("Probability") or 0) / 100 for r in open_rows if r.get("Probability") is not None)
won_amount = sum(float(r.get("Amount") or 0) for r in won_rows)

weight_line = "kräver Probability i Salesforce" if weighted is None else (
    f"{missing_prob} affärer saknar sannolikhet" if missing_prob else "belopp × sannolikhet"
)
theme.kpi_row([
    {"label": "Öppen pipeline", "value": sek(open_amount), "lines": [(f"{len(open_rows)} affärer i FAS 0–3", "flat")]},
    {"label": "Viktad pipeline", "value": "–" if weighted is None else sek(weighted), "lines": [(weight_line, "flat")],
     "placeholder": weighted is None},
    {"label": f"Vunnet {today.year}", "value": sek(won_amount), "lines": [(f"{len(won_rows)} affärer, FAS 4", "flat")]},
    {"label": f"Förlorat {today.year}", "value": sek(sum(float(r.get("Amount") or 0) for r in lost_rows)),
     "lines": [(f"{len(lost_rows)} affärer", "flat"), (f"{inactive_n} inactive visas inte", "flat")]},
])

st.subheader("Pipeline per stadium")
stage_order = ["FAS 0", "FAS 1", "FAS 2", "FAS 3"]
by_stage = {name: 0.0 for name in stage_order}
for r in open_rows:
    _kind, n = classify_stage(r.get("StageName"))
    label = f"FAS {n}" if n is not None else "Övrigt"
    by_stage[label] = by_stage.get(label, 0.0) + float(r.get("Amount") or 0)
stage_names = [n for n in stage_order if n in by_stage] + [n for n in by_stage if n not in stage_order]
fig = go.Figure(go.Bar(
    x=[by_stage[n] / 1e6 for n in stage_names],
    y=stage_names,
    orientation="h",
    marker_color=theme.NAVY,
    text=[sek(by_stage[n]) for n in stage_names],
    textposition="outside",
    hovertemplate="%{y}: %{text}<extra></extra>",
))
layout = theme.chart_layout("Öppen pipeline per stadium", "Belopp (mkr)", "Stadium", height=320)
fig.update_layout(**layout)
fig.update_yaxes(categoryorder="array", categoryarray=list(reversed(stage_names)), title="Stadium")
if by_stage:
    fig.update_xaxes(range=[0, max(by_stage.values()) / 1e6 * 1.28])
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, theme=None)
st.caption("Vågrät stapel i stället för cirkeldiagram, så ett stort FAS 2 inte döljer de andra stadierna. Inactive ingår inte.")

st.subheader("Pipeline per säljare")
per_owner: dict[str, float] = {}
for r in open_rows:
    per_owner[r.get("OwnerName") or "–"] = per_owner.get(r.get("OwnerName") or "–", 0.0) + float(r.get("Amount") or 0)
if not per_owner:
    st.caption("Ingen öppen pipeline i urvalet.")
else:
    owners = sorted(per_owner, key=lambda n: -per_owner[n])
    fig2 = go.Figure(go.Bar(
        x=[per_owner[n] / 1e6 for n in owners],
        y=owners,
        orientation="h",
        marker_color=theme.BLUE,
        text=[sek(per_owner[n]) for n in owners],
        textposition="outside",
    ))
    fig2.update_layout(**theme.chart_layout("Öppen pipeline per säljare", "Belopp (mkr)", "Säljare", height=320))
    fig2.update_yaxes(autorange="reversed", title="Säljare")
    fig2.update_xaxes(range=[0, max(per_owner.values()) / 1e6 * 1.28])
    st.plotly_chart(fig2, width="stretch", config={"displayModeBar": False}, theme=None)

st.subheader("Aktivitet mot Strety-mål")
period = st.segmented_control(
    "Period",
    ["Denna vecka", "Förra veckan", "Denna månad", "Hittills i år"],
    default="Denna vecka",
    key="act_period",
)
period = period or "Denna vecka"
if period == "Denna vecka":
    start = today - dt.timedelta(days=today.weekday())
    end = today
elif period == "Förra veckan":
    start = today - dt.timedelta(days=today.weekday() + 7)
    end = start + dt.timedelta(days=6)
elif period == "Denna månad":
    start, end = today.replace(day=1), today
else:
    start, end = dt.date(today.year, 1, 1), today

targets = scaled_targets(start, end)
weekly_visits = (load_config().get("weekly_visit_target") or {})
people = [n for n in names if not is_pipeline_excluded(n)]
for r in list(opps) + list(tasks):
    owner = r.get("OwnerName") or ""
    if is_pipeline_excluded(owner):
        continue
    first = owner.split(" ")[0]
    if first and first not in people:
        people.append(first)
counts = activity_counts(tasks, visits, people, start, end, selected)
if counts.empty:
    st.caption("Inga säljare i urvalet.")
else:
    counts["Samtal mål"] = round(targets["calls"], 1)
    counts["Dials mål"] = round(targets["dials"], 1)
    counts["Aktiviteter mål"] = round(targets["activities"], 1)
    counts["Besök mål"] = counts["Säljare"].map(
        lambda name: round(scaled_targets(start, end, visits_per_week(name, weekly_visits))["visits"], 1)
    )
    metric = st.segmented_control("Nyckeltal", ["Samtal", "Dials", "Aktiviteter", "Besök"], default="Samtal", key="act_metric")
    metric = metric or "Samtal"
    fig3 = go.Figure()
    fig3.add_bar(name="Utfall", x=counts["Säljare"], y=counts[metric], marker_color=theme.NAVY)
    fig3.add_bar(name="Mål", x=counts["Säljare"], y=counts[f"{metric} mål"], marker_color=theme.LAST_YEAR)
    fig3.update_layout(**theme.chart_layout(f"{metric} mot mål", "Säljare", "Antal", height=360), barmode="group")
    st.plotly_chart(fig3, width="stretch", config={"displayModeBar": False}, theme=None)

    show = counts.copy()
    for col in ("Samtal mål", "Dials mål", "Aktiviteter mål", "Besök mål"):
        show[col] = show[col].map(lambda v: f"{v:.0f}" if float(v) >= 10 else f"{v:.1f}".replace(".", ","))
    st.dataframe(show, hide_index=True, width="stretch")
    st.caption(
        f"{period.lower()} · {start.isoformat()}–{end.isoformat()} · {targets['days']} arbetsdagar. "
        "Mål: 8 samtal/dag, 20 dials/dag och 40 aktiviteter/dag för alla. "
        "Besök läses från dashboard_config: Thomas 8 per vecka, Darius och Deon 6, övriga 6 om de saknas där. "
        "Samtal är TaskSubtype Call med ämne som börjar på Samtal. Dials är alla Call. "
        "Aktiviteter är Status Completed. Besök är Visit_Report__c utom Teams-möten. "
        "Målet skalas med arbetsdagarna i perioden (besök med arbetsdagar / 5)."
    )

st.caption(
    "Sannolikheten i viktad pipeline är fältet Probability på affären. "
    "Det finns ingen egen sannolikhetstabell i dashboard_config.json. Saknas värdet visas viktat belopp som ett streck."
)
