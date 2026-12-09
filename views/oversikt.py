"""Start page: sales, profit, and what needs attention. Swedish UI."""
from __future__ import annotations

import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from views import theme
from views.constants import MONTHS_SV, SALESPEOPLE_ORDER
from views.logic import (
    blank,
    budget_through,
    business_days_between,
    gap_actions,
    gap_same_period,
    goal_of,
    kr_int,
    month_labels,
    pct,
    pct_change,
    push_opportunities,
    sales_by_person,
    np_figures,
    sek,
    split_sales,
    tb_months,
)
from views.repo_io import customer_owners, forecast_rows, load_config, load_gap, load_np, load_tb
from views.sf_client import load_crm, sample_mode

theme.inject()

today = dt.date.today()
year = today.year
selected = st.session_state.get("salesperson") or "Alla"
data, rows, nya, _ovr, _sha = forecast_rows()
parts = split_sales(rows, nya)
cfg = load_config()
budget = {int(k): v for k, v in cfg["monthly_budget"].items()}
tb = load_tb()
gap = load_gap()
owners = customer_owners()

by_person = sales_by_person(rows)
visible = {k: v for k, v in by_person.items() if selected == "Alla" or k == selected}
named_goal = sum(goal_of(r) for r in rows)
if selected == "Alla":
    shown_sales = parts["company"]
else:
    shown_sales = visible.get(selected, {}).get("sales", 0.0)

months_now = tb_months(tb, year)
months_prev = tb_months(tb, year - 1)
ytd_budget, year_budget = budget_through(budget, today, "sales")
gp_budget_ytd, _gp_year_budget = budget_through(budget, today, "gp")
# Company goal is the budget. A salesperson is measured on their own customer goals,
# weighted with the same share of the year the budget has reached.
annual_goal = year_budget if selected == "Alla" else visible.get(selected, {}).get("goal", 0.0)
time_share = (ytd_budget / year_budget) if year_budget else None
time_goal = (annual_goal * time_share) if time_share is not None else None
goal_pct = (shown_sales / time_goal * 100) if time_goal else None

gp_ytd = gp_pct = None
if selected == "Alla" and months_now:
    net_ytd = sum(months_now[0])
    gp_ytd = sum(months_now[1])
    gp_pct = (gp_ytd / net_ytd * 100) if net_ytd else None

gap_now = gap_same_period(gap, year, owners, selected)
gap_prev = gap_same_period(gap, year - 1, owners, selected)
yoy = pct_change(gap_now, gap_prev)

if selected == "Alla" and months_now:
    month_sales = months_now[0][today.month - 1]
else:
    month_sales = visible.get(selected, {}).get("months", [0.0] * 12)[today.month - 1]
last_month_full = months_prev[0][today.month - 1] if (months_prev and selected == "Alla") else None

info = budget.get(today.month) or {}
month_days = float(info.get("days") or 0)
month_goal = None
if selected == "Alla" and month_days:
    elapsed = business_days_between(today.replace(day=1), today)
    month_goal = float(info.get("sales") or 0) * min(elapsed, month_days) / month_days
month_goal_pct = (month_sales / month_goal * 100) if month_goal else None
month_name = MONTHS_SV[today.month - 1].lower()

st.title("Översikt")
who = "alla säljare" if selected == "Alla" else selected
st.caption(f"OptiNord-Dashboard · {today.isoformat()} · {who} · belopp exkl. moms")

if yoy is None or gap_now is None or gap_prev is None:
    yoy_line = ("samma period förra året saknas i GAP-rapporten", "flat")
else:
    yoy_line = (
        f"{pct(yoy, signed=True)} samma period (fakturarader {sek(gap_now)} mot {sek(gap_prev)})",
        theme.tone(yoy),
    )
if goal_pct is None:
    goal_line = ("tidsvägt mål saknas", "flat")
else:
    goal_line = (f"{pct(goal_pct)} av tidsvägt mål (årsmål {sek(annual_goal)})", theme.tone(goal_pct - 100))

month_lines = []
if month_goal_pct is not None:
    month_lines.append((f"{pct(month_goal_pct)} av månadens tidsvägda mål", theme.tone(month_goal_pct - 100)))
elif selected != "Alla":
    month_lines.append(("månadsmål finns bara för bolaget", "flat"))
if last_month_full is not None:
    month_lines.append((f"hela {month_name} förra året: {sek(last_month_full)} (inte samma dagar)", "flat"))
elif selected != "Alla":
    month_lines.append(("samma månad förra året finns inte per säljare", "flat"))
else:
    month_lines.append(("förra årets månad saknas i tb.json", "flat"))

if gp_ytd is None:
    gp_value, gp_pct_value = "–", "–"
    gp_lines = [("GP finns bara på bolagsnivå", "flat")] if selected != "Alla" else [("tb.json saknas", "flat")]
else:
    gp_value, gp_pct_value = sek(gp_ytd), pct(gp_pct)
    gp_lines = [("täckningsbidrag, Fortnox TB", "flat")]
    if gp_budget_ytd:
        gp_lines.append((f"{pct(gp_ytd / gp_budget_ytd * 100)} av tidsvägt TB-mål", theme.tone(gp_ytd - gp_budget_ytd)))

theme.kpi_row([
    {"label": "Försäljning i år", "value": sek(shown_sales), "lines": [yoy_line, goal_line]},
    {"label": f"Försäljning {month_name}", "value": sek(month_sales), "lines": month_lines},
    {"label": "GP", "value": gp_value, "lines": gp_lines},
    {"label": "GP %", "value": gp_pct_value,
     "lines": [("TB / försäljning exkl. moms", "flat")] if gp_pct is not None else gp_lines},
])
st.write("")
np_doc = load_np()
np_now = np_figures(np_doc, year, today.month) if selected == "Alla" else None
if np_now:
    np_cards = [
        {"label": "Nettoresultat", "value": sek(np_now["ytd_np"]),
         "lines": [(f"denna månad {sek(np_now['month_np'])}", "flat"),
                   ("Resultat efter finansiella poster (huvudbok)", "flat")]},
        {"label": "NP %", "value": pct(np_now["ytd_pct"]),
         "lines": [(f"denna månad {pct(np_now['month_pct'])}", "flat"),
                   ("NP / nettoomsättning", "flat")]},
    ]
elif selected != "Alla":
    np_cards = [
        {"label": "Nettoresultat", "value": "–", "placeholder": True, "lines": [("finns bara på bolagsnivå", "flat")]},
        {"label": "NP %", "value": "–", "placeholder": True, "lines": [("finns bara på bolagsnivå", "flat")]},
    ]
else:
    np_cards = [
        {"label": "Nettoresultat", "value": "–", "placeholder": True, "lines": [("kräver kostnadsdata", "flat")]},
        {"label": "NP %", "value": "–", "placeholder": True, "lines": [("kräver kostnadsdata", "flat")]},
    ]
theme.kpi_row(np_cards)
if np_now:
    for note in np_now.get("notes") or []:
        st.caption(note)

with st.expander("Så här är siffrorna räknade"):
    st.markdown(
        f"**Försäljning i år, alla säljare** är namngivna kunder {sek(parts['named'])} "
        f"plus nya kunder {sek(parts['new'])} = {sek(parts['company'])}. "
        f"Källa: {blank((data.get('meta') or {}).get('source'))}. "
        "Det tidigare nyckeltalet 39,53 mkr på Kundprognos var bara de namngivna kunderna, utan nya kunder."
    )
    st.markdown(
        "**Mot förra året** är GAP-rapportens fakturarader för samma datum båda åren. "
        "tb.json har hela förra årets månad, inte samma dagar, och används därför inte i den procenten."
    )
    st.markdown(
        "**Tidsvägt mål** är årsbudgeten (eller säljarens kundmål) gånger hur stor del av årets budget som ligger "
        "fram till idag. **GP** är Fortnox täckningsbidrag från tb.json och finns inte per säljare. "
        "**Nettoresultat** är resultat efter finansiella poster i huvudboken (konto 3000–8799) från np.json. "
        "Procenten är NP delat med nettoomsättning (konto 3000–3799). "
        "Saknas np.json står det kvar att kostnadsdata krävs."
    )

st.subheader("Försäljning per månad")
if selected != "Alla":
    st.caption(f"Grafen är bolagets försäljning. {selected}s kunder står i tabellen under.")
if not months_now or not months_prev:
    st.info("Månadsgrafen kräver tb.json för både i år och förra året.")
else:
    labels = month_labels()
    fig = go.Figure()
    fig.add_bar(name=str(year - 1), x=labels, y=[v / 1e6 for v in months_prev[0]], marker_color=theme.LAST_YEAR)
    fig.add_bar(name=str(year), x=labels, y=[v / 1e6 for v in months_now[0]], marker_color=theme.NAVY)
    fig.add_scatter(
        name="Mål", x=labels,
        y=[float(budget[m]["sales"]) / 1e6 for m in range(1, 13)],
        mode="lines+markers", line=dict(color=theme.GOAL, dash="dash", width=2),
    )
    fig.update_layout(**theme.chart_layout(f"Fakturarader {year} mot {year - 1}", "Månad", "Försäljning (mkr)"))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, theme=None)
    st.caption(
        f"{MONTHS_SV[today.month - 1]} i år är 1–{today.day}. "
        f"{MONTHS_SV[today.month - 1]} förra året är hela månaden. "
        "Mållinjen är hela månadens budget. Summan av årets staplar är bolagets försäljning."
    )

st.subheader("Per säljare")
order = [n for n in SALESPEOPLE_ORDER if n in visible]
order += sorted(n for n in visible if n not in order and n != "Prospect")
if "Prospect" in visible:
    order.append("Prospect")
table_rows = []
for name in order:
    bucket = visible[name]
    goal = bucket["goal"]
    table_rows.append({
        "Säljare": name,
        "Försäljning": kr_int(bucket["sales"]),
        "Mål": kr_int(goal),
        "% av mål": pct(bucket["sales"] / goal * 100) if goal else "–",
        "GP %": "–",
    })
if selected == "Alla" and table_rows:
    table_rows.append({
        "Säljare": "Summa namngivna",
        "Försäljning": kr_int(parts["named"]),
        "Mål": kr_int(sum(goal_of(r) for r in rows)),
        "% av mål": pct(parts["named"] / named_goal * 100) if named_goal else "–",
        "GP %": pct(gp_pct) if gp_pct is not None else "–",
    })
st.dataframe(pd.DataFrame(table_rows), hide_index=True, width="stretch")
st.caption(
    "Namngivna kunder. Nya kunder utan säljare ingår i nyckeltalet Försäljning i år men inte i tabellen. "
    "GP% per säljare finns inte i underlaget. Bolagets GP% står på summaraden när alla säljare visas."
)

st.subheader("Att göra")
left, right = st.columns(2)
actions = gap_actions(gap, owners, selected)
with left:
    st.markdown("**Kunder med tappade eller minskade kategorier**")
    if not actions:
        st.caption("Inga sådana kunder i urvalet.")
    else:
        view = pd.DataFrame(actions)
        view["Tappat"] = view["Tappat"].map(kr_int)
        view["Minskat"] = view["Minskat"].map(kr_int)
        st.dataframe(view, hide_index=True, width="stretch")
        st.caption(f"{len(view)} kunder. Beloppet är förra årets köp i samma period.")
with right:
    st.markdown("**Öppna affärer som behöver en puff**")
    if sample_mode():
        st.warning("Exempeldata — affärerna är inte från Salesforce.")
    opps, _tasks, _visits, status = load_crm(today)
    if status == "offline":
        st.info("Salesforce är inte anslutet, så öppna affärer visas inte här.")
    elif status not in ("live", "sample"):
        st.error("Salesforce svarade inte.")
        st.caption(status)
    else:
        push = push_opportunities(opps, today, selected)
        if not push:
            st.caption("Inga öppna affärer i FAS 0–3 med avslutsdatum inom 30 dagar.")
        else:
            view = pd.DataFrame(push)
            view["Belopp"] = view["Belopp"].map(kr_int)
            view["Viktat"] = view["Viktat"].map(lambda v: "–" if v is None or (isinstance(v, float) and pd.isna(v)) else kr_int(v))
            view["Stängs"] = view.apply(lambda r: ("försenad " if r["Försenad"] else "") + str(r["Stängs"]), axis=1)
            st.dataframe(view.drop(columns=["Försenad"]), hide_index=True, width="stretch")
            st.caption(f"{len(view)} affärer. Inactive ingår inte. Viktat = belopp × Salesforce-sannolikhet.")

meta = data.get("meta") or {}
st.caption(f"Kundsynk: {blank(meta.get('updatedAt'))}.")
