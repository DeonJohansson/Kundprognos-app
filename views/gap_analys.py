"""Sida: GAP-analys – vilka produktkategorier varje kund köper, har slutat köpa eller aldrig köpt.

Datan synkas från Fortnox av GitHub Actions i det privata repot Kundprognos-2026
(.github/workflows/gap-sync.yml) och läses här från gap_report.json. Visas som tydliga
tabeller i Excel-stil.
"""
import datetime as dt
import io
from zoneinfo import ZoneInfo
import os
import base64
import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
from views.logic import blank, sek  # noqa: E402
from views.theme import LAST_YEAR, NAVY, chart_layout, inject as inject_theme  # noqa: E402

DATA_REPO = "DeonJohansson/Kundprognos-2026"
MISSING_CAT = "Okategoriserad"

# Muted heatmap. Never-bought is light grey; red is only for categories that were actually lost.
FILL = {"lost": "background-color:#F6E4E1;color:#7A3E38", "never": "background-color:#F3F5F7;color:#8A97A6",
        "down": "background-color:#F8F1E3;color:#7A6240", "new": "background-color:#E6F2EB;color:#1F7A4D",
        "grow": "background-color:#F4F8F5;color:#1C2B3A", "ok": ""}
PILL = {"Tappad": "background-color:#F6E4E1;color:#7A3E38;font-weight:600",
        "Minskar": "background-color:#F8F1E3;color:#7A6240;font-weight:600",
        "Aldrig köpt": "background-color:#F3F5F7;color:#6B7785"}
GAP_CSS = """
<style>
.gap-head { display:flex; justify-content:space-between; align-items:flex-end; gap:24px; margin:4px 0 14px; }
.gap-head h1 { margin:0; font-size:1.85rem; font-weight:700; letter-spacing:-0.02em; color:#1C2B3A; }
.gap-head p { margin:6px 0 0; color:#5C6B7A; font-size:0.95rem; max-width:46rem; }
.gap-time { color:#5C6B7A; font-size:0.84rem; text-align:right; white-space:nowrap; line-height:1.4; }
.gap-kpi { background:#fff; border:1px solid #E4E8EE; border-radius:12px; padding:14px 16px 12px; min-height:112px; }
.gap-val { font-size:26px; line-height:1.1; font-weight:700; color:#1C2B3A; font-variant-numeric:tabular-nums; letter-spacing:-0.02em; }
.gap-lab { margin-top:6px; font-size:12px; letter-spacing:0.04em; text-transform:uppercase; color:#5C6B7A; font-weight:650; }
.gap-pill { display:inline-block; margin-top:8px; font-size:12px; font-weight:600; padding:2px 8px; border-radius:999px; background:#F4F6F8; color:#1C2B3A; }
.gap-pill.up { background:#E7F2EC; color:#1F7A4D; }
.gap-pill.down { background:#F6E4E1; color:#7A3E38; }
.gap-block { background:#fff; border:1px solid #E4E8EE; border-radius:12px; padding:16px 18px 14px; margin:12px 0 4px; }
.gap-block .gap-val { font-size:28px; }
.gap-bar { display:flex; height:10px; border-radius:99px; overflow:hidden; background:#F4F6F8; margin:12px 0 8px; }
.gap-bar i { display:block; height:100%; }
.gap-bar .lost { background:#C9857A; }
.gap-bar .down { background:#D4B483; }
.gap-split { display:flex; gap:22px; flex-wrap:wrap; font-size:13px; color:#5C6B7A; }
.gap-split b { color:#1C2B3A; font-weight:650; }
.gap-dot { display:inline-block; width:8px; height:8px; border-radius:99px; margin-right:6px; }
.gap-legend { display:flex; flex-wrap:wrap; gap:14px 18px; font-size:12px; color:#5C6B7A; margin:2px 0 8px; }
.gap-sw { display:inline-block; width:12px; height:12px; border-radius:3px; margin-right:6px; vertical-align:-2px; border:1px solid rgba(28,43,58,0.06); }
</style>
"""
STATUS_TXT = {"lost": "Tappad", "down": "Minskar", "never": "Aldrig köpt", "new": "Ny i år", "grow": "Växer", "ok": "Stabil"}


# ---------------------------------------------------------------- data från det privata repot
def _local_base():
    return os.environ.get("OPTINORD_DATA_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _token():
    if os.environ.get("OPTINORD_DATA_DIR"):
        return None
    try:
        return st.secrets.get("GITHUB_TOKEN")
    except Exception:
        return None


def _gh(path, raw=True):
    token = _token()
    if not token:                     # lokalt testläge: läs filen bredvid appen eller i OPTINORD_DATA_DIR
        p = os.path.join(_local_base(), path)
        if os.path.exists(p):
            return open(p, encoding="utf-8").read()
        if os.environ.get("OPTINORD_DATA_DIR"):
            return None
        st.error("GITHUB_TOKEN saknas i appens Secrets.")
        st.stop()
    r = requests.get(f"https://api.github.com/repos/{DATA_REPO}/contents/{path}", timeout=60, headers={
        "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28",
        "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json"})
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        st.error(f"Kunde inte hämta {path} från GitHub ({r.status_code}).")
        st.stop()
    return r.text


@st.cache_data(ttl=900, show_spinner="Hämtar GAP-data …")
def load_ds():
    raw = _gh("gap_report.json")
    return json.loads(raw) if raw else None


@st.cache_data(ttl=300, show_spinner=False)
def load_status():
    raw = _gh("gap_status.json")
    return json.loads(raw) if raw else {}


@st.cache_data(ttl=900, show_spinner=False)
def load_tb():
    if not _token():     # lokalt testläge
        lp = os.path.join(_local_base(), "tb.json")
        return json.load(open(lp, encoding="utf-8")) if os.path.exists(lp) else None
    raw = _gh("tb.json")
    return json.loads(raw) if raw else None


ds = load_ds()
status = load_status()
if not ds:
    st.title("GAP-analys")
    if status and not status.get("ok"):
        st.error(f"Synken från Fortnox misslyckades: {status.get('error', 'okänt fel')}")
    else:
        st.info("GAP-rapporten byggs just nu från Fortnox (första gången hämtas fyra års fakturor och det kan "
                "ta upp till ett par timmar). Ladda om sidan senare.")
    st.stop()


# ---------------------------------------------------------------- data som matriser
@st.cache_data(show_spinner=False)
def arrays(generated: str, _ds):
    years, cats, custs = _ds["years"], _ds["categories"], _ds["customers"]
    NC, NK, NY = len(custs), len(cats), len(years)
    full = np.zeros((NC, NK, NY))
    ytd = np.zeros((NC, NK, NY))
    for c, k, y, f, t in _ds["cells"]:
        full[c, k, y] = f
        ytd[c, k, y] = t
    cust = pd.DataFrame(custs, columns=["Kundnr", "Kund", "Ort", "Aktiv"])
    return full, ytd, cust


FULL, YTD, CUST = arrays(ds["generated"], ds)
YEARS, CATS = ds["years"], ds["categories"]


def status_matrix(V, yi, p1):
    v = V[:, :, yi]
    ever = (V[:, :, :yi] > 0).any(axis=2) if yi > 0 else np.zeros(v.shape, bool)
    st_ = np.full(v.shape, "ok", dtype=object)
    st_[(v <= 0) & ever] = "lost"
    st_[(v <= 0) & ~ever] = "never"
    st_[(v > 0) & ~ever] = "new"
    st_[(v > 0) & ever & (p1 > 0) & (v < p1 * 0.7)] = "down"
    st_[(v > 0) & ever & (p1 > 0) & (v > p1 * 1.15)] = "grow"
    return st_


def short(v):
    return sek(v)


def kr(v):
    """Belopp i hela kronor: 1 234 567 kr. Noll/saknas visas som –."""
    if v is None or (isinstance(v, float) and np.isnan(v)) or round(v) == 0:
        return "–"
    return f"{v:,.0f} kr".replace(",", "\u00a0")


def pct_txt(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    sign = "+" if v > 0 else ("−" if v < 0 else "")
    return sign + f"{abs(v):.0f} %"


def pct(a, b):
    return round((a - b) / b * 100) if b > 0 else None


def excel_bytes(df, sheet):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, index=False, sheet_name=sheet[:31])
    return buf.getvalue()


# ---------------------------------------------------------------- kolumnval (standard sparas i datarepot)
SET_FILE = "gap_settings.json"


def _put(path, text, sha, message):
    token = _token()
    if not token:                     # lokalt testläge
        folder = os.path.dirname(os.path.join(_local_base(), path))
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(_local_base(), path), "w", encoding="utf-8").write(text)
        return True, None
    body = {"message": message, "content": base64.b64encode(text.encode("utf-8")).decode()}
    if sha:
        body["sha"] = sha
    r = requests.put(f"https://api.github.com/repos/{DATA_REPO}/contents/{path}", json=body, timeout=30, headers={
        "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"})
    if r.status_code in (200, 201):
        return True, None
    if r.status_code in (409, 422):
        return False, "Någon annan sparade samtidigt. Ladda om sidan och försök igen."
    if r.status_code in (401, 403):
        return False, "GitHub-nyckeln saknar skrivbehörighet (Contents: Read and write)."
    return False, f"GitHub svarade {r.status_code}."


def gap_settings():
    if "gap_set" not in st.session_state:
        if not _token():     # lokalt testläge
            lp = os.path.join(_local_base(), SET_FILE)
            st.session_state["gap_set"] = (json.load(open(lp, encoding="utf-8")) if os.path.exists(lp) else {}, None)
        else:
            meta = _gh(SET_FILE, raw=False)
            j = json.loads(meta) if meta else None
            st.session_state["gap_set"] = ((json.loads(base64.b64decode(j["content"]).decode("utf-8")), j["sha"])
                                           if j else ({}, None))
    return st.session_state["gap_set"]


def col_picker(tab, title, cols, fixed, yr):
    """Popover för att välja kolumner i en tabell. Returnerar kolumnerna som ska visas.
    Standard sparas som *dolda* kolumner, så nya kategorier syns automatiskt. Årtal sparas
    som {år}/{fjol} så att valet gäller oavsett vilket år man tittar på."""
    def sid(c):
        return str(c).replace(str(yr), "{år}").replace(str(yr - 1), "{fjol}")

    def label(i):
        return i.replace("{år}", str(yr)).replace("{fjol}", str(yr - 1))

    sett, sha = gap_settings()
    hidden_default = set(sett.get("hidden_columns", {}).get(tab, []))
    opts = [sid(c) for c in cols if c not in fixed]
    key = f"gap_cols_{tab}"
    if key not in st.session_state or set(st.session_state.get(key + "_opts", [])) != set(opts):
        prev_sel = st.session_state.get(key)
        known = set(st.session_state.get(key + "_opts", []))
        st.session_state[key] = ([o for o in opts if o in prev_sel or o not in known] if prev_sel is not None
                                 else [o for o in opts if o not in hidden_default])
        st.session_state[key + "_opts"] = opts
    with st.popover(f"Kolumner ({len(st.session_state[key]) + len(fixed)} av {len(cols)})", width="stretch"):
        st.multiselect(f"Visa kolumner i {title}", opts, key=key, format_func=label,
                       help=f"{', '.join(fixed)} visas alltid. Valet gäller direkt för dig.")
        b1, b2 = st.columns(2)
        if b1.button("Visa alla", key=key + "_all", width="stretch"):
            st.session_state[key] = list(opts)
            st.rerun()
        if b2.button("Återställ standard", key=key + "_reset", width="stretch"):
            st.session_state[key] = [o for o in opts if o not in hidden_default]
            st.rerun()
        st.divider()
        st.caption(f"Spara de valda kolumnerna som standard i {title}. Alla som öppnar rapporten ser då dessa kolumner.")
        if st.button("Spara som standard för alla", key=key + "_save", type="primary", width="stretch"):
            hid = [o for o in opts if o not in st.session_state[key]]
            new = {**sett, "hidden_columns": {**sett.get("hidden_columns", {}), tab: hid}}
            ok, err = _put(SET_FILE, json.dumps(new, ensure_ascii=False, indent=1), sha,
                           f"GAP-analys: standardkolumner i {title}")
            st.session_state.pop("gap_set", None)
            st.session_state["gap_flash"] = (ok, f"Standardkolumnerna i {title} är sparade." if ok else err)
            st.rerun()
    chosen = set(st.session_state[key])
    return [c for c in cols if c in fixed or sid(c) in chosen]


# ---------------------------------------------------------------- sidhuvud och filter
inject_theme()
st.markdown(GAP_CSS, unsafe_allow_html=True)
if "gap_flash" in st.session_state:
    _ok, _msg = st.session_state.pop("gap_flash")
    (st.success if _ok else st.error)(_msg)
st.markdown(
    f"<div class='gap-head'><div><h1>GAP-analys</h1>"
    f"<p>Köp per produktkategori, exklusive moms. Alla kunder i Fortnox, inte bara de namngivna i kundprognosen.</p></div>"
    f"<div class='gap-time'>Synkad {ds['generated']}<br>{blank(ds.get('categoryField'))}</div></div>",
    unsafe_allow_html=True,
)

with st.container(border=True):
    f = st.columns([1.15, 0.7, 1.7, 1.45, 1.15, 1.05], vertical_alignment="bottom")
    mode = f[0].segmented_control("Period", ["Samma period", "Hela året"], default="Samma period", key="gap_mode") or "Samma period"
    yr = f[1].selectbox("År", YEARS[::-1], key="gap_year")
    q = f[2].text_input("Sök", placeholder="Kund, nummer eller ort", key="gap_q")
    flt = f[3].selectbox("Urval", ["Alla kunder", "Kunder med gap", "Kunder med tappade kategorier"], key="gap_filter")
    hide_empty = f[4].checkbox("Dölj kunder utan köp", value=True, key="gap_hide")
    show_inactive = f[5].toggle("Inaktiva kunder", key="gap_inactive")

V = YTD if mode == "Samma period" else FULL
yi = YEARS.index(yr)
cur = V[:, :, yi]
# Innevarande år är inte slut: jämför alltid mot samma period förra året (jan – dagens datum),
# även i läget "Hela året", annars ser det ut som att allt har minskat.
running = yr == int(ds["today"][:4])
prev = (YTD if running else V)[:, :, yi - 1] if yi > 0 else np.zeros(cur.shape)
ST = status_matrix(V, yi, prev)

base = CUST.copy()
base["Totalt"] = cur.sum(axis=1)
base["Föregående år"] = prev.sum(axis=1)
base["Gap"] = ((ST == "lost") | (ST == "never")).sum(axis=1)
base["Tappade"] = (ST == "lost").sum(axis=1)
base["Köp någon gång"] = (V > 0).any(axis=(1, 2))

mask = np.ones(len(base), bool)
if not show_inactive:
    mask &= base["Aktiv"].astype(bool).to_numpy()
if hide_empty:
    mask &= base["Köp någon gång"].to_numpy()
if q:
    hay = (base["Kund"].fillna("").astype(str) + " " + base["Kundnr"].fillna("").astype(str) + " "
           + base["Ort"].fillna("").astype(str)).str.lower()
    mask &= hay.str.contains(q.strip().lower(), regex=False).to_numpy()
if flt == "Kunder med gap":
    mask &= (base["Gap"] > 0).to_numpy()
elif flt == "Kunder med tappade kategorier":
    mask &= (base["Tappade"] > 0).to_numpy()
idx = np.flatnonzero(mask)
salesperson = st.session_state.get("salesperson") or "Alla"
try:
    from views.repo_io import customer_owners
    owners = customer_owners()
except Exception:
    owners = {}
    if salesperson != "Alla":
        st.warning("Säljarfiltret kunde inte kopplas till kundnumren.")
if salesperson != "Alla" and owners:
    idx = np.array([
        i for i in idx
        if owners.get(str(CUST.at[i, "Kundnr"]).strip()) == salesperson
    ], dtype=int)

# ---------------------------------------------------------------- nyckeltal
tot, ptot = cur[idx].sum(), prev[idx].sum()
buyers = int((cur[idx].sum(axis=1) > 0).sum())
cats_bought = int((cur[idx] > 0).sum())
lost_cnt = int((ST[idx] == "lost").sum())
lost_mask = (ST[idx] == "lost") & (prev[idx] > 0)
lost_val = float(prev[idx][lost_mask].sum())
down_mask = ST[idx] == "down"
down_val = float((prev[idx] - cur[idx])[down_mask].sum())
d = pct(tot, ptot)
per_ytd = "jan–" + ds["today"][8:10].lstrip("0") + "/" + ds["today"][5:7].lstrip("0")
per = per_ytd if mode == "Samma period" else "helår"
per_cmp = per_ytd if (mode == "Samma period" or running) else "helår"
def _pill(delta):
    if delta is None:
        return ""
    kind = "down" if delta < 0 else ("up" if delta > 0 else "")
    sign = "−" if delta < 0 else ("+" if delta > 0 else "")
    return f"<span class='gap-pill {kind}'>{sign}{abs(delta):.0f} % mot {yr - 1} ({per_cmp})</span>"


avg_cats = f"{cats_bought / buyers:.1f}".replace(".", ",") if buyers else "–"
cover = (cats_bought / (buyers * len(CATS)) * 100 if buyers else 0)
lost_n = int(lost_mask.sum())
down_n = int(down_mask.sum())
gap_back = lost_val + down_val
lost_share = (lost_val / gap_back * 100) if gap_back else 0
down_share = (down_val / gap_back * 100) if gap_back else 0
cards = [
    (short(tot), f"Försäljning {yr} ({per})", _pill(d)),
    (f"{buyers:,}".replace(",", "\u00a0"), "Köpande kunder",
     f"<span class='gap-pill'>{avg_cats} av {len(CATS)} kategorier</span>"),
    (f"{lost_cnt:,}".replace(",", "\u00a0"), "Tappade kategorier",
     f"<span class='gap-pill'>{short(lost_val)} i {yr - 1}</span>"),
    (f"{cover:.0f} %", "Kategoritäckning",
     "<span class='gap-pill'>andel kund × kategori med köp</span>"),
]
cols = st.columns(4)
for col, (value, label, extra) in zip(cols, cards):
    col.markdown(f"<div class='gap-kpi'><div class='gap-val'>{value}</div><div class='gap-lab'>{label}</div>{extra}</div>",
                 unsafe_allow_html=True)
st.markdown(
    f"<div class='gap-block'><div class='gap-lab'>Gap att ta tillbaka · {per_cmp}</div>"
    f"<div class='gap-val'>{kr(gap_back) if gap_back else '0 kr'}</div>"
    f"<div class='gap-bar'><i class='lost' style='width:{lost_share:.1f}%'></i>"
    f"<i class='down' style='width:{down_share:.1f}%'></i></div>"
    f"<div class='gap-split'>"
    f"<span><i class='gap-dot' style='background:#C9857A'></i><b>{kr(lost_val) if lost_val else '0 kr'}</b> tappat"
    f" · {lost_n:,} kund × kategori</span>".replace(",", "\u00a0")
    + f"<span><i class='gap-dot' style='background:#D4B483'></i><b>{kr(down_val) if down_val else '0 kr'}</b> minskat"
    f" · {down_n:,} kund × kategori</span>".replace(",", "\u00a0")
    + "</div></div>",
    unsafe_allow_html=True,
)
who = "alla säljare" if salesperson == "Alla" else salesperson
st.caption(
    f"{len(idx)} kunder i urvalet · {who}. "
    f"Tappat är det kunderna köpte {yr - 1} ({per_cmp}) i kategorier utan köp {yr}. "
    f"Minskat är nedgången där köpet fallit mer än 30 %. Tomma celler visas som –."
)
if running and mode == "Hela året":
    st.caption(f"{yr} pågår fortfarande, så jämförelser mot {yr - 1} görs mot samma period ({per_ytd}), "
               "inte mot hela förra året.")

t1, t2, t3, t4 = st.tabs(["Matris", "Gap-lista", "Kategorier", "TB%"])

# ---------------------------------------------------------------- matris
with t1:
    st.markdown(
        "<div class='gap-legend'>"
        "<span><i class='gap-sw' style='background:#F6E4E1'></i>Tappad</span>"
        "<span><i class='gap-sw' style='background:#F8F1E3'></i>Minskar mer än 30 %</span>"
        "<span><i class='gap-sw' style='background:#E6F2EB'></i>Ny i år</span>"
        "<span><i class='gap-sw' style='background:#F4F8F5'></i>Växer</span>"
        "<span><i class='gap-sw' style='background:#F3F5F7'></i>Aldrig köpt</span>"
        "</div>",
        unsafe_allow_html=True,
    )
    mr = st.columns([5, 1.3], vertical_alignment="center")
    mr[0].caption(f"{len(idx)} kunder. Störst gap först. Belopp för valt år, högerställda.")
    with mr[1]:
        mcols = col_picker("matris", "Matris", ["Kundnr", "Kund", "Ort", f"Totalt {yr}", "Förändring %", "Gap", *CATS],
                           ["Kund"], yr)
    sub = base.iloc[idx].copy()
    mat = pd.DataFrame(cur[idx], columns=CATS)
    sts = pd.DataFrame(ST[idx], columns=CATS)
    # Largest gap first, then the bigger accounts, so equal gap counts stay commercially ordered.
    order = np.lexsort((-sub["Föregående år"].to_numpy(), -sub["Tappade"].to_numpy(), -sub["Gap"].to_numpy()))
    sub, mat, sts = sub.iloc[order].reset_index(drop=True), mat.iloc[order].reset_index(drop=True), sts.iloc[order].reset_index(drop=True)
    chg = [pct(a, b) for a, b in zip(sub["Totalt"], sub["Föregående år"])]
    table = pd.concat([pd.DataFrame({
        "Kundnr": sub["Kundnr"].map(blank), "Kund": sub["Kund"].map(blank), "Ort": sub["Ort"].map(blank),
        f"Totalt {yr}": sub["Totalt"].round(0).astype("int64"), "Förändring %": chg, "Gap": sub["Gap"]}), mat.round(0).astype("int64")], axis=1)
    if len(table) > 1500:
        st.info(f"Visar de 1 500 största av {len(table)} kunder – använd sök eller urval för att hitta fler, "
                "eller ladda ner hela tabellen som Excel.")
    shown = table.head(1500).copy()
    colors = pd.DataFrame("", index=shown.index, columns=shown.columns)
    for c in CATS:
        colors[c] = sts[c].head(1500).map(FILL)
    # Preformat so a missing change is a dash, not the word None.
    display = shown.copy()
    display["Förändring %"] = display["Förändring %"].map(pct_txt)
    for c in [f"Totalt {yr}", *CATS]:
        display[c] = display[c].map(kr)
    display["Gap"] = display["Gap"].map(lambda v: "–" if pd.isna(v) else f"{int(v)}")
    money_cols = [c for c in [f"Totalt {yr}", "Förändring %", "Gap", *CATS] if c in display.columns]
    styler = (display.style.apply(lambda _: colors, axis=None)
              .set_properties(subset=money_cols, **{"text-align": "right", "font-variant-numeric": "tabular-nums"})
              .set_properties(subset=["Kund"], **{"font-weight": "600"}))
    cfg = {"Kund": st.column_config.TextColumn("Kund", width="large", pinned=True),
           "Kundnr": st.column_config.TextColumn("Kundnr", width="small", pinned=True)}
    st.dataframe(styler, hide_index=True, width="stretch", height=640, row_height=32, column_config=cfg, column_order=mcols)
    st.download_button("Ladda ner matrisen som Excel", excel_bytes(table, f"Matris {yr}"),
                       f"GAP-matris-{yr}.xlsx", key="dl_mat")

    # ---- artiklar per kategori (Excel)
    @st.cache_data(show_spinner=False)
    def articles_in_category(generated, k_idx, _ds):
        idxs = {i for i, a in enumerate(_ds.get("articles", [])) if a[3] == k_idx}
        per_year, buyers = {}, {}
        for c, a, y, f_, t_ in _ds.get("artCells", []):
            if a in idxs:
                per_year.setdefault(a, [0.0] * len(_ds["years"]))[y] += f_
                buyers.setdefault(a, set()).add(c)
        recs = []
        for i in sorted(idxs):
            a = _ds["articles"][i]
            rec = {"Artikelnummer": str(a[0]), "Benämning": a[1], "EAN": a[2], "Kategori": _ds["categories"][k_idx]}
            for y_i, y in enumerate(_ds["years"]):
                rec[f"Försäljning {y} (kr)"] = round(per_year.get(i, [0.0] * len(_ds["years"]))[y_i])
            rec["Antal kunder"] = len(buyers.get(i, ()))
            recs.append(rec)
        df = pd.DataFrame(recs)
        return df.sort_values(f"Försäljning {_ds['years'][-1]} (kr)", ascending=False) if len(df) else df

    st.markdown("<div class='gap-lab' style='margin-top:16px'>Artiklar i en kategori</div>", unsafe_allow_html=True)
    missing = MISSING_CAT
    ac = st.columns([2, 2, 3])
    cat_pick = ac[0].selectbox("Kategori", CATS, index=CATS.index(missing) if missing in CATS else 0,
                               key="gap_artcat", label_visibility="collapsed")
    arts_df = articles_in_category(ds["generated"], CATS.index(cat_pick), ds)
    safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in cat_pick).strip() or "kategori"
    ac[1].download_button(f"Ladda ner {len(arts_df)} artiklar som Excel", excel_bytes(arts_df, safe),
                          f"GAP-artiklar-{safe}.xlsx", key="dl_artcat", disabled=len(arts_df) == 0,
                          width="stretch")
    ac[2].caption(f"Alla artiklar i vald kategori med artikelnummer, benämning, EAN, försäljning per år och "
                  f"antal kunder. Kategorin kommer från fältet {ds.get('categoryField', '')} i Fortnox.")

# ---------------------------------------------------------------- gap-lista
with t2:
    gl = st.columns([2.2, 1.8, 1.4], vertical_alignment="bottom")
    with_never = gl[0].checkbox("Ta med kategorier som kunden aldrig köpt", value=False, key="gap_never")
    group_owner = gl[1].checkbox("Gruppera per säljare", value=False, key="gap_group")
    with gl[2]:
        gcols = col_picker("gaplista", "Gap-listan", ["Kundnr", "Kund", "Kategori", "Status", str(yr), str(yr - 1),
                                                     "Snitt tidigare år", "Bästa år"], ["Kund"], yr)
    wanted = {"lost", "down"} | ({"never"} if with_never else set())
    rows = []
    sub_st, sub_cur = ST[idx], cur[idx]
    sub_prev_years = V[idx, :, :yi]
    for i, ci in enumerate(idx):
        for kk in range(len(CATS)):
            s_ = sub_st[i, kk]
            if s_ not in wanted:
                continue
            hist = sub_prev_years[i, kk]
            prior_amt = round(prev[ci, kk]) if yi > 0 else 0
            now_amt = round(sub_cur[i, kk])
            stake = prior_amt if s_ == "lost" else (max(prior_amt - now_amt, 0) if s_ == "down" else round(hist.max()) if hist.size else 0)
            rows.append({"Kundnr": blank(CUST.at[ci, "Kundnr"]), "Kund": blank(CUST.at[ci, "Kund"]), "Kategori": blank(CATS[kk]),
                         "Säljare": owners.get(str(CUST.at[ci, "Kundnr"]).strip(), "–"),
                         "Status": STATUS_TXT[s_], str(yr): now_amt,
                         str(yr - 1): prior_amt,
                         "Snitt tidigare år": round(hist.mean()) if hist.size else 0,
                         "Bästa år": round(hist.max()) if hist.size else 0,
                         "_rank": {"lost": 0, "down": 1, "never": 2}[s_], "_stake": stake})
    if not rows:
        st.info("Inga gap för valt urval.")
    else:
        g = pd.DataFrame(rows)
        sort_cols = (["Säljare", "_rank", "_stake"] if group_owner else ["_rank", "_stake"])
        sort_asc = ([True, True, False] if group_owner else [True, False])
        g = g.sort_values(sort_cols, ascending=sort_asc).drop(columns=["_rank", "_stake"])
        if not group_owner:
            g = g.drop(columns=["Säljare"])
        show_cols = (["Säljare"] + gcols) if group_owner else gcols
        st.caption(f"{len(g)} rader" + (" · grupperade per säljare" if group_owner else "")
                   + (" · visar de 5 000 första" if len(g) > 5000 else "")
                   + ". Tappade sorteras på störst belopp förra året.")
        gs = g.head(5000)
        money = [c for c in [str(yr), str(yr - 1), "Snitt tidigare år", "Bästa år"] if c in gs.columns]
        gst = (gs.style.apply(lambda col: col.map(PILL).fillna(""), subset=["Status"])
               .format({c: kr for c in money}, na_rep="–")
               .set_properties(subset=money, **{"text-align": "right", "font-variant-numeric": "tabular-nums"}))
        st.dataframe(gst, hide_index=True, width="stretch", height=640, row_height=32, column_order=show_cols,
                     column_config={"Kund": st.column_config.TextColumn("Kund", width="large", pinned=True),
                                    "Säljare": st.column_config.TextColumn("Säljare", width="small", pinned=True)})
        st.download_button("Ladda ner gap-listan som Excel", excel_bytes(g, f"Gap {yr}"), f"GAP-lista-{yr}.xlsx", key="dl_gap")

# ---------------------------------------------------------------- kategorier
with t3:
    active = (cur[idx].sum(axis=1) > 0)
    crow = []
    for kk, name in enumerate(CATS):
        tot_k, prev_k = cur[idx, kk].sum(), prev[idx, kk].sum()
        b = int((cur[idx, kk] > 0).sum())
        crow.append({"Kategori": name, f"Försäljning {yr}": round(tot_k), f"Försäljning {yr - 1}": round(prev_k),
                     "Förändring %": pct(tot_k, prev_k), "Köpande kunder": b,
                     "Penetration %": round(b / active.sum() * 100) if active.sum() else 0,
                     "Tappade kunder": int((ST[idx, kk] == "lost").sum()),
                     "Aldrig köpt": int((ST[idx, kk] == "never").sum())})
    cdf = pd.DataFrame(crow).sort_values(f"Försäljning {yr}", ascending=False)
    cat_names = cdf["Kategori"].tolist()
    fig = go.Figure()
    fig.add_bar(name=str(yr - 1), y=cat_names, x=cdf[f"Försäljning {yr - 1}"] / 1e6, orientation="h", marker_color=LAST_YEAR)
    fig.add_bar(name=str(yr), y=cat_names, x=cdf[f"Försäljning {yr}"] / 1e6, orientation="h", marker_color=NAVY)
    fig.update_layout(**chart_layout(f"Försäljning per kategori, {yr} mot {yr - 1}", "Försäljning (mkr)", "", height=max(320, 28 * len(cdf) + 90)), barmode="group")
    fig.update_yaxes(autorange="reversed", title="")
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False})
    cr = st.columns([5, 1.4], vertical_alignment="center")
    cr[0].caption(f"{len(cdf)} kategorier. Förändring är färgad text, inte en bakgrund.")
    with cr[1]:
        ccols = col_picker("kategorier", "Kategorier", list(cdf.columns), ["Kategori"], yr)

    def _chg_color(v):
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return "color:#5C6B7A;text-align:right"
        return "color:#1F7A4D;text-align:right" if v >= 0 else "color:#7A3E38;text-align:right"

    money_c = [f"Försäljning {yr}", f"Försäljning {yr - 1}"]
    cst = (cdf.style.format({f"Försäljning {yr}": kr, f"Försäljning {yr - 1}": kr, "Förändring %": pct_txt,
                             "Penetration %": lambda v: f"{v:.0f} %"}, na_rep="–")
           .apply(lambda col: [_chg_color(v) for v in col], subset=["Förändring %"])
           .set_properties(subset=money_c + ["Köpande kunder", "Penetration %", "Tappade kunder", "Aldrig köpt"],
                           **{"text-align": "right", "font-variant-numeric": "tabular-nums"}))
    st.dataframe(cst, hide_index=True, width="stretch", height=min(48 + 32 * len(cdf), 720), row_height=32, column_order=ccols,
                 column_config={"Kategori": st.column_config.TextColumn("Kategori", width="large", pinned=True)})
    st.download_button("Ladda ner kategorierna som Excel", excel_bytes(cdf, f"Kategorier {yr}"),
                       f"GAP-kategorier-{yr}.xlsx", key="dl_cat")

# ---------------------------------------------------------------- TB% per produktkategori
MON_SV = ["Januari", "Februari", "Mars", "April", "Maj", "Juni", "Juli", "Augusti", "September", "Oktober",
          "November", "December"]


def pct2(v):
    return "–" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v * 100:,.2f} %".replace(",", " ").replace(".", ",")


def pe(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"{v * 100:+.2f}".replace(".", ",") + " p.e."


def tb_color(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "color:#5C6B7A;text-align:right"
    if v < 0:
        return "color:#7A3E38;text-align:right"
    return "color:#1F7A4D;text-align:right" if v >= 0.35 else ("color:#7A6240;text-align:right" if v >= 0.20 else "color:#5C6B7A;text-align:right")


with t4:
    tbd = load_tb()     # tb.json: {"y2026": {"year", "updatedAt", "source", "cats": {kat: {"net": [12], "tb": [12]}}}}
    TBY = {int(v.get("year") or k[1:]): v for k, v in (tbd or {}).items() if isinstance(v, dict) and v.get("cats")}
    if not TBY:
        st.info("Ingen TB-data ännu. Den fylls i vid nästa synk från Fortnox.")
    else:
        today = dt.date.fromisoformat(ds["today"])
        tyears = sorted(TBY, reverse=True)
        tc = st.columns([0.8, 1.6, 3.2, 1.4], vertical_alignment="center")
        ty = tc[0].selectbox("År", tyears, key="tb_year", label_visibility="collapsed")
        running_tb = ty == today.year
        per_opts = ["all"] + list(range(12))
        per_lbl = {"all": f"Helår {ty}", **{i: f"{MON_SV[i]} {ty}" for i in range(12)}}
        per_opts = ["ytd", *per_opts]
        per_lbl = {"ytd": f"Hittills {ty}", **per_lbl}
        if st.session_state.get("tb_per") not in per_opts or st.session_state.get("tb_year_prev") != ty:
            # Hittills i år, inte den månad som just har börjat.
            st.session_state["tb_per"] = "ytd" if running_tb else "all"
            st.session_state["tb_year_prev"] = ty
        tp = tc[1].selectbox("Period", per_opts, format_func=lambda o: per_lbl[o], key="tb_per",
                             label_visibility="collapsed")
        tc[2].caption("TB% = täckningsbidrag / försäljning exkl. moms (Fortnox TB%). Jämförs med samma period "
                      "föregående år. Sök, urval och säljare påverkar inte fliken — TB är inte uppdelat per kund.")

        def tb_vals(d_, per):
            """(försäljning, TB) för en kategori och ett år under vald period."""
            n_, t_ = d_.get("net") or [0.0] * 12, d_.get("tb") or [0.0] * 12
            if per == "all":
                return sum(n_), sum(t_)
            if per == "ytd":
                return sum(n_[:today.month]), sum(t_[:today.month])
            return n_[per], t_[per]

        cur_cats, prev_cats = TBY[ty]["cats"], (TBY.get(ty - 1) or {}).get("cats", {})
        rows_tb = []
        for cat in cur_cats:
            c_, p_ = cur_cats.get(cat, {}), prev_cats.get(cat, {})
            net, tbv = tb_vals(c_, tp)
            pnet, ptb = tb_vals(p_, tp)
            if abs(net) < 0.5 and abs(tbv) < 0.5:
                continue
            rows_tb.append({"Produktkategori": cat, "Försäljning (kr)": net, "TB (kr)": tbv,
                            "TB%": tbv / net if abs(net) >= 0.5 else None,
                            "_pnet": pnet, "_ptb": ptb,
                            "TB% föreg. år": ptb / pnet if abs(pnet) >= 0.5 else None})
        tdf = pd.DataFrame(rows_tb, columns=["Produktkategori", "Försäljning (kr)", "TB (kr)", "TB%", "_pnet", "_ptb",
                                             "TB% föreg. år"])
        tot_net, tot_tb = tdf["Försäljning (kr)"].sum(), tdf["TB (kr)"].sum()
        p_net, p_tb = tdf["_pnet"].sum(), tdf["_ptb"].sum()
        tot_pct = tot_tb / tot_net if abs(tot_net) >= 0.5 else None
        p_pct = p_tb / p_net if abs(p_net) >= 0.5 else None
        tdf["Andel av TB"] = tdf["TB (kr)"] / tot_tb if abs(tot_tb) >= 0.5 else None
        tdf["Förändring"] = tdf["TB%"] - tdf["TB% föreg. år"]
        tdf = tdf.drop(columns=["_pnet", "_ptb"]).sort_values("Försäljning (kr)", ascending=False).reset_index(drop=True)
        tdf = tdf[["Produktkategori", "Försäljning (kr)", "TB (kr)", "TB%", "Andel av TB", "TB% föreg. år", "Förändring"]]

        ranked = tdf[(tdf["Försäljning (kr)"] > 0) & tdf["TB%"].notna()]
        best = ranked.loc[ranked["TB%"].astype(float).idxmax()] if len(ranked) else None
        worst = ranked.loc[ranked["TB%"].astype(float).idxmin()] if len(ranked) else None
        tb_cards = [
            (short(tot_net), "Försäljning", f"<span class='gap-pill'>{per_lbl[tp]}</span>"),
            (short(tot_tb), "Täckningsbidrag", "<span class='gap-pill'>TB i kronor</span>"),
            (pct2(tot_pct), "TB%",
             "" if tot_pct is None or p_pct is None else f"<span class='gap-pill'>{pe(tot_pct - p_pct)} mot {ty - 1}</span>"),
            (blank(best["Produktkategori"]) if best is not None else "–", "Högst TB%",
             f"<span class='gap-pill'>{pct2(best['TB%']) if best is not None else '–'}</span>"),
            (blank(worst["Produktkategori"]) if worst is not None else "–", "Lägst TB%",
             f"<span class='gap-pill'>{pct2(worst['TB%']) if worst is not None else '–'}</span>"),
        ]
        kk = st.columns(5)
        for col, (value, label, extra) in zip(kk, tb_cards):
            col.markdown(f"<div class='gap-kpi'><div class='gap-val' style='font-size:22px'>{value}</div><div class='gap-lab'>{label}</div>{extra}</div>",
                         unsafe_allow_html=True)
        st.caption(f"{len(tdf)} kategorier med försäljning i vald period, plus summaraden. "
                   "Förändringen är procentenheter mot samma period föregående år.")

        chart_df = tdf[tdf["TB%"].notna()].copy()
        if len(chart_df):
            fig_tb = go.Figure()
            bar_colors = ["#C9857A" if v < 0 else NAVY for v in chart_df["TB%"]]
            fig_tb.add_bar(name="TB%", y=chart_df["Produktkategori"], x=chart_df["TB%"] * 100,
                           orientation="h", marker_color=bar_colors)
            if tot_pct is not None:
                fig_tb.add_vline(x=tot_pct * 100, line_dash="dash", line_color="#1F4E79", line_width=1.5,
                                 annotation_text=f"Snitt {pct2(tot_pct)}", annotation_position="top right")
            fig_tb.update_layout(**chart_layout(f"TB% per kategori, {per_lbl[tp]}", "TB%", "",
                                                height=max(320, 26 * len(chart_df) + 90)))
            fig_tb.update_yaxes(autorange="reversed", title="")
            st.plotly_chart(fig_tb, width="stretch", theme=None, config={"displayModeBar": False})

        summa = pd.DataFrame([{"Produktkategori": f"Summa ({len(tdf)} kategorier)", "Försäljning (kr)": tot_net,
                               "TB (kr)": tot_tb, "TB%": tot_pct, "Andel av TB": 1.0 if len(tdf) else None,
                               "TB% föreg. år": p_pct,
                               "Förändring": (tot_pct - p_pct) if tot_pct is not None and p_pct is not None else None}])
        show_tb = pd.concat([tdf, summa], ignore_index=True)
        with tc[3]:
            tbcols = col_picker("tb", "TB%", list(show_tb.columns), ["Produktkategori"], ty)
        last = len(show_tb) - 1

        def tb_style(df):
            out = pd.DataFrame("", index=df.index, columns=df.columns)
            for c in ("TB%", "TB% föreg. år"):
                out[c] = df[c].map(tb_color)
            out["Förändring"] = df["Förändring"].map(lambda v: "text-align:right;color:#5C6B7A" if v is None or pd.isna(v) else
                                                     ("text-align:right;color:#1F7A4D" if v > 0.00005 else ("text-align:right;color:#7A3E38" if v < -0.00005 else "text-align:right")))
            for c in ("Försäljning (kr)", "TB (kr)"):
                out[c] = df[c].map(lambda v: "text-align:right;color:#7A3E38" if v is not None and not pd.isna(v) and v < 0 else "text-align:right")
            out.iloc[last] = out.iloc[last] + ";font-weight:700;background-color:#E8EEF4"
            return out

        tst = show_tb.style.apply(tb_style, axis=None).format(
            {"Försäljning (kr)": lambda v: f"{v:,.0f}".replace(",", " "),
             "TB (kr)": lambda v: f"{v:,.0f}".replace(",", " ").replace("-", "−"),
             "TB%": pct2, "Andel av TB": pct2, "TB% föreg. år": pct2, "Förändring": pe}, na_rep="–")
        st.dataframe(tst, hide_index=True, width="stretch", column_order=tbcols, row_height=32,
                     height=min(48 + 32 * len(show_tb), 720),
                     column_config={"Produktkategori": st.column_config.TextColumn("Produktkategori", width="large",
                                                                                   pinned=True)})
        xl = show_tb.copy()
        for c in ("TB%", "Andel av TB", "TB% föreg. år", "Förändring"):
            xl[c] = xl[c].map(lambda v: None if v is None or pd.isna(v) else round(v * 100, 2))
        xl = xl.rename(columns={"TB%": "TB %", "Andel av TB": "Andel av TB %", "TB% föreg. år": "TB % föreg. år",
                                "Förändring": "Förändring (p.e.)"})
        xl["Försäljning (kr)"] = xl["Försäljning (kr)"].round(0)
        xl["TB (kr)"] = xl["TB (kr)"].round(0)
        if tp == "all":
            per_file = "Helar"
        elif tp == "ytd":
            per_file = "Hittills"
        else:
            per_file = f"{int(tp) + 1:02d}"
        st.download_button("Ladda ner TB% som Excel", excel_bytes(xl, f"TB {ty}"), f"TB_per_kategori_{ty}_{per_file}.xlsx",
                           key="dl_tb")
        upd = TBY[ty].get("updatedAt", "")
        try:
            upd = dt.datetime.fromisoformat(upd).astimezone(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            pass
        st.caption(f"Källa: {TBY[ty].get('source', 'Fortnox')} · uppdaterad {upd}")

# ---------------------------------------------------------------- fot
st.caption("Synkas automatiskt från Fortnox varannan timme på vardagar, en gång per dag på helger.")
if status and not status.get("ok"):
    st.caption(f"Senaste synken misslyckades ({status.get('at', '')[:16].replace('T', ' ')} UTC): "
               f"{status.get('error', '')}. Rapporten visar senaste lyckade data.")
