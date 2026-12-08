"""Försäljning och kunder: Fortnox-månader plus kundprognosen. Swedish UI.

Edits still go to overrides.json. The logged name is the person chosen in the sidebar.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import streamlit as st

from views import theme
from views.constants import MONTHS_SV
from views.logic import blank, goal_of, kr_int, pct, sek, split_sales, tb_months
from views.repo_io import fetch_colsettings, forecast_rows, load_config, load_tb, write_text

theme.inject()

TZ = ZoneInfo("Europe/Stockholm")
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
EDIT_FIELDS = ["Säljare", "2026 Mål", "Possible Increase", "Total 2026 Goal"]
FIXED_COLS = ["Kundnamn"]
COLSET_FILE = "kundprognos_settings.json"
MONEY = {
    "2024 Försäljning", "2025 Försäljning", "2026 Mål", "Possible Increase", "Total 2026 Goal",
    "TOTAL", *MONTHS_EN,
}

data, rows, nya, ovr, ovr_sha = forecast_rows()
selected = st.session_state.get("salesperson") or "Alla"
actor = st.session_state.get("actor") or ""
if actor.startswith("—"):
    actor = ""


def frame(source, main: bool) -> pd.DataFrame:
    recs = []
    for r in source:
        months = (list(r.get("m") or []) + [None] * 12)[:12]
        rec = {"id": r["id"], "Kundnamn": r.get("n") or ""}
        if main:
            rec.update({
                "Län": r.get("lan") or "",
                "Industry": r.get("ind") or "",
                "Säljare": r.get("sal") or "",
                "2024 Försäljning": r.get("y24"),
                "2025 Försäljning": r.get("y25"),
                "2026 Mål": r.get("mal"),
                "Possible Increase": r.get("inc"),
                "Total 2026 Goal": goal_of(r),
                "Noteringar": r.get("note") or "",
            })
        for i, name in enumerate(MONTHS_EN):
            rec[name] = months[i]
        total = sum(x or 0 for x in months)
        rec["TOTAL"] = total
        if main:
            goal = goal_of(r)
            rec["% of Goal"] = (total / goal * 100) if goal else None
        rec["Fortnox kundnr"] = r.get("fnr") or ""
        recs.append(rec)
    df = pd.DataFrame(recs).set_index("id") if recs else pd.DataFrame()
    for c in df.columns:
        if pd.api.types.is_numeric_dtype(df[c]) and c != "% of Goal":
            df[c] = df[c].round(0)
    return df


df_main = frame(rows, True)
df_nya = frame(nya, False)
if selected != "Alla" and len(df_main):
    df_main = df_main[df_main["Säljare"] == selected]
if selected != "Alla" and len(df_nya):
    df_nya = df_nya[df_nya["Säljare"] == selected] if "Säljare" in df_nya.columns else df_nya.iloc[0:0]


def filters(df: pd.DataFrame, key: str, with_dims: bool) -> pd.DataFrame:
    if df.empty:
        return df
    cols = st.columns([2, 1, 1] if with_dims else [1])
    q = cols[0].text_input("Sök", placeholder="Sök kund, län, bransch …", key=f"q_{key}", label_visibility="collapsed")
    out = df
    if with_dims:
        for col, name in zip(cols[1:], ["Län", "Industry"]):
            opts = sorted(v for v in df[name].dropna().unique() if v)
            sel = col.multiselect(name, opts, key=f"{name}_{key}", placeholder=name, label_visibility="collapsed")
            if sel:
                out = out[out[name].isin(sel)]
    if q:
        text_cols = [c for c in ("Kundnamn", "Län", "Industry", "Säljare", "Noteringar", "Fortnox kundnr") if c in out.columns]
        hay = pd.Series("", index=out.index, dtype="object")
        for c in text_cols:
            hay = hay + " " + out[c].fillna("").astype(str).str.lower()
        out = out[hay.str.contains(q.strip().lower(), regex=False).to_numpy(dtype=bool)]
    return out


def totals_row(df: pd.DataFrame, main: bool) -> pd.DataFrame:
    t = {c: (None if pd.api.types.is_numeric_dtype(df[c]) else "") for c in df.columns}
    t["Kundnamn"] = f"Summa ({len(df)} rader)"
    for c in df.columns:
        if pd.api.types.is_numeric_dtype(df[c]) and c != "% of Goal":
            t[c] = df[c].fillna(0).sum()
    if main and "TOTAL" in t:
        g = t.get("Total 2026 Goal") or 0
        t["% of Goal"] = (t["TOTAL"] / g * 100) if g else None
    return pd.DataFrame([t])


def present(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in out.columns:
        if c in MONEY:
            out[c] = out[c].map(lambda v: "–" if pd.isna(v) else kr_int(v))
        elif c == "% of Goal":
            out[c] = out[c].map(lambda v: "–" if pd.isna(v) else pct(v))
        elif out[c].dtype == object:
            out[c] = out[c].map(blank)
    return out


def excel_bytes(df: pd.DataFrame, sheet: str) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, index=False, sheet_name=sheet[:31])
    return buf.getvalue()


def txt(v):
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


def num_or_none(v):
    if v is None or (isinstance(v, float) and pd.isna(v)) or v == "":
        return None
    f = float(v)
    return int(f) if f.is_integer() else round(f, 2)


def fmt_val(v):
    if v is None or v == "":
        return ""
    if isinstance(v, (int, float)) and not (isinstance(v, float) and pd.isna(v)):
        return kr_int(v)
    return str(v)


def save_edits(before: pd.DataFrame, after: pd.DataFrame, who: str):
    base = {r["id"]: r for r in data.get("rows", [])}
    rows_ovr = {k: dict(v) for k, v in ovr.get("rows", {}).items()}
    log = list(ovr.get("log", []))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    changes = 0
    for rid in after.index:
        if rid not in before.index or str(rid).startswith("Summa"):
            continue
        b, a = before.loc[rid], after.loc[rid]
        mal_changed = num_or_none(a["2026 Mål"]) != num_or_none(b["2026 Mål"])
        inc_changed = num_or_none(a["Possible Increase"]) != num_or_none(b["Possible Increase"])
        tg_changed = num_or_none(a["Total 2026 Goal"]) != num_or_none(b["Total 2026 Goal"])
        sal_changed = txt(a["Säljare"]) != txt(b["Säljare"])
        if not (mal_changed or inc_changed or tg_changed or sal_changed):
            continue
        o = rows_ovr.get(rid, {})
        new = {"sal": txt(a["Säljare"]), "mal": num_or_none(a["2026 Mål"]), "inc": num_or_none(a["Possible Increase"])}
        auto_total = (new["mal"] or 0) + (new["inc"] or 0)
        if tg_changed and num_or_none(a["Total 2026 Goal"]) != auto_total:
            new["tg"] = num_or_none(a["Total 2026 Goal"])
        else:
            new["tg"] = None
        orig = base.get(rid, {})
        for f in ("sal", "mal", "inc", "tg"):
            old_eff = o.get(f, orig.get(f))
            if new[f] != old_eff:
                log.append({"at": now, "by": who, "id": rid, "kund": orig.get("n", rid),
                            "falt": f, "fran": old_eff, "till": new[f]})
                changes += 1
            if f == "tg":
                if new["tg"] is None:
                    o.pop("tg", None)
                else:
                    o["tg"] = new["tg"]
            elif new[f] == orig.get(f):
                o.pop(f, None)
            else:
                o[f] = new[f]
        if o:
            rows_ovr[rid] = o
        else:
            rows_ovr.pop(rid, None)
    if not changes:
        return True, "Inga ändringar att spara."
    doc = {"rows": rows_ovr, "log": log[-1000:], "updatedAt": now}
    ok, err = write_text("overrides.json", json.dumps(doc, ensure_ascii=False, indent=1), ovr_sha,
                         f"Manuell ändring av {changes} värde(n) i kundprognosen ({who})")
    if ok:
        st.session_state.pop("ovr", None)
        return True, f"Sparat: {changes} ändring(ar)."
    return False, err


parts = split_sales(rows, nya)
meta = data.get("meta") or {}
try:
    upd_txt = datetime.fromisoformat(meta.get("updatedAt")).astimezone(TZ).strftime("%Y-%m-%d kl. %H:%M")
except Exception:
    upd_txt = blank(meta.get("updatedAt"))

st.title("Försäljning och kunder")
st.caption(f"Kundlista och fakturor · uppdaterad {upd_txt} · {blank(meta.get('source'))}")
if msg := st.session_state.pop("flash", None):
    st.toast(msg[1], icon="✅" if msg[0] else "⚠️")

# Monthly company view (the old Fortnox page), from the synced files — no per-invoice calls.
tb = load_tb()
cfg = load_config()
budget = {int(k): v for k, v in cfg["monthly_budget"].items()}
now_m = tb_months(tb, dt.date.today().year)
prev_m = tb_months(tb, dt.date.today().year - 1)
if selected == "Alla" and now_m and prev_m:
    st.subheader("Månad mot budget")
    mrows = []
    for i, name in enumerate(MONTHS_SV):
        label = f"{name} hittills" if i + 1 == dt.date.today().month else name
        net, gp = now_m[0][i], now_m[1][i]
        mrows.append({
            "Månad": label,
            "Budget": kr_int(budget[i + 1]["sales"]),
            "Utfall": kr_int(net),
            "GP": kr_int(gp),
            "GP %": pct(gp / net * 100) if net else "–",
            "Fg år": kr_int(prev_m[0][i]),
        })
    st.dataframe(pd.DataFrame(mrows), hide_index=True, width="stretch", height=280)
    st.caption(
        "Utfall och GP är fakturarader från tb.json (samma täckningsbidrag som Fortnox TB). "
        "Pågående månad är hittills. Förra året är hela månaden. "
        "Sidan hämtar inte längre varje faktura från Fortnox."
    )
elif selected != "Alla":
    st.caption(f"Månadstabellen är bolagets. Under visas {selected}s kunder.")

tab1, tab2, tab3 = st.tabs(["Kunder 2026", "Nya kunder", "Ändringslogg"])

with tab1:
    view = filters(df_main, "main", True) if len(df_main) else df_main
    hide0 = st.toggle("Dölj 0 kr-rader", key="hide0")
    if hide0 and len(view):
        view = view[view["TOTAL"].fillna(0) != 0]
    if len(view) and "TOTAL" in view.columns:
        view = view.sort_values("TOTAL", ascending=False, kind="mergesort", na_position="last")
    named_total = float(view["TOTAL"].sum()) if len(view) else 0.0
    named_goal = float(view["Total 2026 Goal"].sum()) if len(view) else 0.0
    y25 = float(view["2025 Försäljning"].fillna(0).sum()) if len(view) else 0.0
    theme.kpi_row([
        {"label": "Namngivna kunder", "value": sek(named_total),
         "lines": [(f"{len(view)} rader i urvalet", "flat")]},
        {"label": "Mål", "value": sek(named_goal),
         "lines": [(pct(named_total / named_goal * 100) + " av mål" if named_goal else "–", "flat")]},
        {"label": "2025, namngivna", "value": sek(y25), "lines": [("hela förra året, inte samma period", "flat")]},
        {"label": "Bolaget inkl. nya", "value": sek(parts["company"]) if selected == "Alla" else "–",
         "lines": [(f"nya kunder {sek(parts['new'])}" if selected == "Alla" else "nya kunder saknar säljare", "flat")]},
    ])
    st.caption(
        "Namngivna kunder är prognoslistan. Nya kunder ligger på nästa flik och ingick inte i det gamla "
        "nyckeltalet 39,53 mkr. Bolagets total är namngivna plus nya."
        if selected == "Alla" else
        f"Visar kunder där säljare är {selected}."
    )

    colset, colset_sha = fetch_colsettings(COLSET_FILE, "colset")
    all_cols = list(view.columns) if len(view) else []
    saved_default = [c for c in colset.get("default_columns", []) if c in all_cols] or all_cols
    if "kp_cols" not in st.session_state:
        st.session_state["kp_cols"] = [c for c in saved_default if c not in FIXED_COLS]
    bar = st.columns([3, 1.6])
    edit = bar[0].toggle("Redigera säljare, mål och possible increase", key="edit_mode")
    with bar[1].popover(f"Kolumner ({len(st.session_state['kp_cols']) + len(FIXED_COLS)} av {len(all_cols)})"):
        st.multiselect("Visa kolumner", [c for c in all_cols if c not in FIXED_COLS], key="kp_cols")
        b1, b2 = st.columns(2)
        if b1.button("Visa alla", width="stretch"):
            st.session_state["kp_cols"] = [c for c in all_cols if c not in FIXED_COLS]
            st.rerun()
        if b2.button("Återställ", width="stretch"):
            st.session_state["kp_cols"] = [c for c in saved_default if c not in FIXED_COLS]
            st.rerun()
        st.caption("Spara de valda kolumnerna som standard för alla som öppnar rapporten.")
        if st.button("Spara som standard", type="primary", width="stretch"):
            chosen = FIXED_COLS + [c for c in all_cols if c in st.session_state["kp_cols"]]
            ok, err = write_text(COLSET_FILE, json.dumps({**colset, "default_columns": chosen}, ensure_ascii=False, indent=1),
                                 colset_sha, f"Standardkolumner i kundprognosen: {len(chosen)} kolumner")
            st.session_state.pop("colset", None)
            st.session_state["flash"] = (ok, "Standardkolumnerna är sparade." if ok else err)
            st.rerun()
    shown_cols = FIXED_COLS + [c for c in all_cols if c in st.session_state["kp_cols"]]
    if edit:
        shown_cols += [c for c in EDIT_FIELDS if c not in shown_cols]

    if view.empty:
        st.info("Inga kunder i urvalet.")
    elif not edit:
        combined = pd.concat([view[shown_cols], totals_row(view, True)[shown_cols]], ignore_index=True)
        st.dataframe(present(combined), hide_index=True, width="stretch", height=560)
        st.caption(f"{len(view)} kunder plus summaraden i samma tabell.")
    else:
        st.caption("Ändringarna sparas först när du klickar på Spara. Total 2026 Goal blir mål + possible increase "
                   "om du inte skriver en egen total. Summaraden visas under tabellen medan du redigerar.")
        if not actor:
            st.warning("Välj vem du är i sidomenyn. Ändringen sparas på det namnet, inte som okänd.")
        cfg_cols = {}
        for c in view.columns:
            if c == "% of Goal":
                cfg_cols[c] = st.column_config.NumberColumn(c, format="%.1f")
            elif c in MONEY or c == "TOTAL":
                cfg_cols[c] = st.column_config.NumberColumn(c, format="%.0f", step=1)
        edited = st.data_editor(
            view, column_config=cfg_cols, column_order=shown_cols, hide_index=True,
            width="stretch", height=560,
            disabled=[c for c in view.columns if c not in EDIT_FIELDS], key="editor",
        )
        auto = edited["2026 Mål"].fillna(0) + edited["Possible Increase"].fillna(0)
        mal_inc_changed = ((edited["2026 Mål"].fillna(0) != view["2026 Mål"].fillna(0))
                           | (edited["Possible Increase"].fillna(0) != view["Possible Increase"].fillna(0)))
        tg_untouched = edited["Total 2026 Goal"].fillna(0) == view["Total 2026 Goal"].fillna(0)
        edited.loc[mal_inc_changed & tg_untouched, "Total 2026 Goal"] = auto[mal_inc_changed & tg_untouched]
        n_changed = sum(
            1 for rid in edited.index
            if txt(edited.at[rid, "Säljare"]) != txt(view.at[rid, "Säljare"])
            or any(num_or_none(edited.at[rid, c]) != num_or_none(view.at[rid, c])
                   for c in ("2026 Mål", "Possible Increase", "Total 2026 Goal"))
        )
        st.dataframe(present(totals_row(edited, True)[shown_cols]), hide_index=True, width="stretch")
        st.caption(f"{n_changed} rad(er) ändrade · sparas som {actor or '–'}")
        if st.button("Spara ändringar", type="primary", disabled=n_changed == 0 or not actor):
            ok, text = save_edits(view, edited, actor)
            st.session_state["flash"] = (ok, text)
            if ok:
                st.session_state.pop("editor", None)
            st.rerun()
    if meta.get("unmatchedCount"):
        with st.expander(f"{meta['unmatchedCount']} kunder är inte kopplade till Fortnox"):
            st.write(", ".join(meta.get("unmatched") or []))
    if len(view):
        export = pd.concat([view[shown_cols], totals_row(view, True)[shown_cols]], ignore_index=True)
        st.download_button("Ladda ner som Excel", excel_bytes(export, "Kunder 2026"), "Kundprognos_2026.xlsx")

with tab2:
    view2 = filters(df_nya, "nya", False) if len(df_nya) else df_nya
    if hide0_nya := st.toggle("Dölj 0 kr-rader", key="hide0_nya", value=False):
        if len(view2):
            view2 = view2[view2["TOTAL"].fillna(0) != 0]
    total_new = float(view2["TOTAL"].sum()) if len(view2) else 0.0
    theme.kpi_row([
        {"label": "Nya kunder", "value": sek(total_new), "lines": [(f"{len(view2)} rader", "flat")]},
        {"label": "Med försäljning", "value": str(int((view2["TOTAL"] > 0).sum()) if len(view2) else 0),
         "lines": [("rader över 0 kr", "flat")]},
    ])
    if view2.empty:
        st.info("Inga nya kunder i urvalet." if selected != "Alla" else "Inga nya kunder.")
    else:
        ordered = view2.sort_values("TOTAL", ascending=False)
        combined = pd.concat([ordered, totals_row(ordered, False)], ignore_index=True)
        st.dataframe(present(combined), hide_index=True, width="stretch", height=560)
        st.caption(f"{len(ordered)} kunder plus summaraden.")
        st.download_button("Ladda ner som Excel", excel_bytes(combined, "Nya kunder"), "Nya_kunder_2026.xlsx")

with tab3:
    log = list(reversed(ovr.get("log") or []))
    if not log:
        st.info("Inga manuella ändringar ännu.")
    else:
        names = {"sal": "Säljare", "mal": "2026 Mål", "inc": "Possible Increase", "tg": "Total 2026 Goal"}
        st.caption(f"{len(log)} ändringar. Nya rader får namnet som är valt under Jag är.")
        st.dataframe(pd.DataFrame([{
            "Tid": datetime.fromisoformat(x["at"]).astimezone(TZ).strftime("%Y-%m-%d %H:%M"),
            "Av": blank(x.get("by")),
            "Kund": blank(x.get("kund")),
            "Fält": names.get(x.get("falt"), x.get("falt")),
            "Från": fmt_val(x.get("fran")),
            "Till": "(Mål + Increase)" if x.get("till") is None and x.get("falt") == "tg" else fmt_val(x.get("till")),
        } for x in log]), hide_index=True, width="stretch")
