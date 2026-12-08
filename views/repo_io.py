"""Read and write the private data repo. Never invent a file that is not there.

Local runs can set OPTINORD_DATA_DIR to a folder with the same JSON files.
That path is for screenshots and tests. Production keeps using GitHub.
"""
from __future__ import annotations

import base64
import json
import os

import requests
import streamlit as st

from views.logic import apply_overrides, ordered_names

DATA_REPO = "DeonJohansson/Kundprognos-2026"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _token():
    if os.environ.get("OPTINORD_DATA_DIR"):
        return None
    try:
        return st.secrets.get("GITHUB_TOKEN") or None
    except Exception:
        return None


def _local(path: str) -> str:
    base = os.environ.get("OPTINORD_DATA_DIR") or ROOT
    return os.path.join(base, path)


def _headers():
    return {
        "Authorization": f"Bearer {_token()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def read_text(path: str):
    """Return file text, or None if the file does not exist."""
    token = _token()
    if not token:
        p = _local(path)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return f.read()
        return None
    r = requests.get(
        f"https://api.github.com/repos/{DATA_REPO}/contents/{path}",
        headers={**_headers(), "Accept": "application/vnd.github.raw+json"},
        timeout=60,
    )
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        st.error(f"Kunde inte hämta {path} från GitHub ({r.status_code}).")
        st.stop()
    return r.text


def read_json(path: str):
    raw = read_text(path)
    if raw is None:
        return None
    return json.loads(raw)


def read_json_sha(path: str):
    """(document, sha). sha is None in local mode."""
    token = _token()
    if not token:
        doc = read_json(path)
        return (doc if doc is not None else {}), None
    r = requests.get(
        f"https://api.github.com/repos/{DATA_REPO}/contents/{path}",
        headers=_headers(),
        timeout=30,
    )
    if r.status_code == 404:
        return {}, None
    if r.status_code != 200:
        st.error(f"Kunde inte hämta {path} från GitHub ({r.status_code}).")
        st.stop()
    j = r.json()
    if j.get("encoding") == "base64" and j.get("content"):
        text = base64.b64decode(j["content"]).decode("utf-8")
    else:
        text = requests.get(j["download_url"], headers=_headers(), timeout=30).text
    return json.loads(text), j.get("sha")


def write_text(path: str, text: str, sha, message: str):
    token = _token()
    if not token:
        folder = os.path.dirname(_local(path))
        os.makedirs(folder, exist_ok=True)
        with open(_local(path), "w", encoding="utf-8") as f:
            f.write(text)
        return True, None
    body = {"message": message, "content": base64.b64encode(text.encode("utf-8")).decode()}
    if sha:
        body["sha"] = sha
    r = requests.put(
        f"https://api.github.com/repos/{DATA_REPO}/contents/{path}",
        headers=_headers(),
        json=body,
        timeout=30,
    )
    if r.status_code in (200, 201):
        return True, None
    if r.status_code in (409, 422):
        return False, "Någon annan sparade samtidigt. Ladda om sidan och gör ändringen igen."
    if r.status_code in (401, 403):
        return False, "GitHub-nyckeln saknar skrivbehörighet (Contents: Read and write)."
    return False, f"GitHub svarade {r.status_code}."


@st.cache_data(ttl=900, show_spinner="Hämtar data …")
def load_data():
    doc = read_json("data.json")
    if not doc:
        st.error("data.json saknas i datarepot.")
        st.stop()
    return doc


@st.cache_data(ttl=900, show_spinner=False)
def load_gap():
    return read_json("gap_report.json")


@st.cache_data(ttl=900, show_spinner=False)
def load_tb():
    return read_json("tb.json")


@st.cache_data(ttl=900, show_spinner=False)
def load_np():
    """Monthly net profit. None when np.json has not been synced yet."""
    return read_json("np.json")


@st.cache_data(ttl=3600, show_spinner=False)
def load_config():
    doc = read_json("dashboard_config.json")
    if not doc or not doc.get("monthly_budget"):
        st.error("dashboard_config.json saknas — budget och säljarmål kan inte visas.")
        st.stop()
    return doc


@st.cache_data(ttl=300, show_spinner=False)
def load_gap_status():
    return read_json("gap_status.json") or {}


def fetch_overrides():
    if "ovr" not in st.session_state:
        doc, sha = read_json_sha("overrides.json")
        st.session_state["ovr"] = (doc or {"rows": {}, "log": []}, sha)
    return st.session_state["ovr"]


def fetch_colsettings(path: str, state_key: str):
    if state_key not in st.session_state:
        doc, sha = read_json_sha(path)
        st.session_state[state_key] = (doc or {}, sha)
    return st.session_state[state_key]


def forecast_rows():
    data = load_data()
    ovr, sha = fetch_overrides()
    rows = apply_overrides(data.get("rows") or [], ovr)
    return data, rows, data.get("nya") or [], ovr, sha


def salesperson_names():
    _data, rows, _nya, _ovr, _sha = forecast_rows()
    found = {(r.get("sal") or "").strip() for r in rows}
    return ordered_names(found)


def customer_owners():
    _data, rows, _nya, _ovr, _sha = forecast_rows()
    out = {}
    for r in rows:
        sal = (r.get("sal") or "").strip()
        if not sal:
            continue
        for nr in str(r.get("fnr") or "").split(","):
            nr = nr.strip()
            if nr:
                out[nr] = sal
    return out


def clear_cached_data():
    load_data.clear()
    load_gap.clear()
    load_tb.clear()
    load_np.clear()
    load_config.clear()
    load_gap_status.clear()
    st.session_state.pop("ovr", None)
    st.session_state.pop("colset", None)
    st.session_state.pop("gap_set", None)
