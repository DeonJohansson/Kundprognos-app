"""Salesforce connection and the Strety activity counts.

The page at /salesforce still exchanges the OAuth code, because that is the
callback the connected app already uses. Numbers are never filled in when the
query fails.
"""
from __future__ import annotations

import datetime as dt
import os

import pandas as pd
import requests
import streamlit as st

from views.constants import DEFAULT_SF_REDIRECT_URI
from views.logic import is_completed, is_dial, is_msi, person_matches

API_VERSION = "v60.0"
LOGIN_BASE = "https://login.salesforce.com"
TOKEN_URL = f"{LOGIN_BASE}/services/oauth2/token"
SF_TOKEN_FILE = "salesforce_refresh_token.txt"


def sample_mode() -> bool:
    return os.environ.get("OPTINORD_SAMPLE_SF") == "1"


def _secrets() -> dict:
    try:
        if "dashboard" in st.secrets:
            return dict(st.secrets["dashboard"])
        return dict(st.secrets)
    except Exception:
        return {}


def redirect_uri(sec: dict | None = None) -> str:
    sec = _secrets() if sec is None else sec
    return sec.get("SALESFORCE_REDIRECT_URI") or DEFAULT_SF_REDIRECT_URI


@st.cache_resource
def _pkce_store():
    return {}


def build_authorize_url() -> str:
    import base64
    import hashlib
    import secrets as pysecrets
    import urllib.parse
    sec = _secrets()
    code_verifier = pysecrets.token_urlsafe(64)
    state = pysecrets.token_urlsafe(16)
    _pkce_store()[state] = code_verifier
    challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode("utf-8")).digest()).rstrip(b"=").decode()
    params = {
        "client_id": sec["SALESFORCE_CONSUMER_KEY"],
        "redirect_uri": redirect_uri(sec),
        "response_type": "code",
        "scope": "api refresh_token offline_access",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    return f"{LOGIN_BASE}/services/oauth2/authorize?{urllib.parse.urlencode(params)}"


def exchange_code(code: str, state: str) -> None:
    sec = _secrets()
    code_verifier = _pkce_store().pop(state, None)
    if not code_verifier:
        raise RuntimeError("Inloggningssessionen gick förlorad. Klicka på Anslut igen och slutför inloggningen i samma flik.")
    resp = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": sec["SALESFORCE_CONSUMER_KEY"],
            "client_secret": sec["SALESFORCE_CONSUMER_SECRET"],
            "redirect_uri": redirect_uri(sec),
            "code_verifier": code_verifier,
        },
        timeout=15,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Kunde inte slutföra inloggningen ({resp.status_code}).")
    tokens = resp.json()
    _load, save_refresh_token = _token_store()
    save_refresh_token(tokens["refresh_token"], SF_TOKEN_FILE)


def _token_store():
    from views.dash_token_store import load_refresh_token, save_refresh_token
    return load_refresh_token, save_refresh_token


def connection() -> str:
    """sample | offline | connect | live. Offline and connect do not invent numbers."""
    if sample_mode():
        return "sample"
    sec = _secrets()
    if not sec.get("SALESFORCE_CONSUMER_KEY") or not sec.get("SALESFORCE_CONSUMER_SECRET"):
        return "offline"
    try:
        load_refresh_token, _save = _token_store()
        token = load_refresh_token(SF_TOKEN_FILE, "SALESFORCE_REFRESH_TOKEN")
    except Exception:
        return "offline"
    return "live" if token else "connect"


@st.cache_resource
def _session_state():
    return {"access_token": None, "instance_url": None, "expires_at": 0}


def get_session():
    import time
    state = _session_state()
    if state["access_token"] and time.time() < state["expires_at"]:
        return state["access_token"], state["instance_url"]
    sec = _secrets()
    load_refresh_token, save_refresh_token = _token_store()
    refresh = load_refresh_token(SF_TOKEN_FILE, "SALESFORCE_REFRESH_TOKEN")
    resp = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": sec["SALESFORCE_CONSUMER_KEY"],
            "client_secret": sec["SALESFORCE_CONSUMER_SECRET"],
        },
        timeout=15,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Kunde inte ansluta till Salesforce ({resp.status_code}).")
    data = resp.json()
    if data.get("refresh_token"):
        save_refresh_token(data["refresh_token"], SF_TOKEN_FILE)
    state["access_token"] = data["access_token"]
    state["instance_url"] = data["instance_url"]
    state["expires_at"] = time.time() + 3300
    return data["access_token"], data["instance_url"]


def soql(access_token, instance_url, query: str) -> list[dict]:
    headers = {"Authorization": f"Bearer {access_token}"}
    url = f"{instance_url}/services/data/{API_VERSION}/query"
    records = []
    resp = requests.get(url, headers=headers, params={"q": query}, timeout=30)
    if resp.status_code != 200:
        raise RuntimeError(f"Salesforce-fel ({resp.status_code}): {resp.text[:300]}")
    data = resp.json()
    records.extend(data.get("records") or [])
    while not data.get("done", True):
        resp = requests.get(f"{instance_url}{data['nextRecordsUrl']}", headers=headers, timeout=30)
        if resp.status_code != 200:
            raise RuntimeError(f"Salesforce-fel vid nästa sida ({resp.status_code}).")
        data = resp.json()
        records.extend(data.get("records") or [])
    return records


def _owner(value) -> str:
    if isinstance(value, dict):
        return value.get("Name") or ""
    return ""


def _flatten_opps(records: list[dict]) -> list[dict]:
    out = []
    for rec in records:
        out.append({
            "Id": rec.get("Id"),
            "Name": rec.get("Name"),
            "Amount": rec.get("Amount") or 0,
            "StageName": rec.get("StageName"),
            "Probability": rec.get("Probability"),
            "CloseDate": rec.get("CloseDate"),
            "IsClosed": rec.get("IsClosed"),
            "IsWon": rec.get("IsWon"),
            "OwnerName": _owner(rec.get("Owner")),
        })
    return out


def _sample_opps(today: dt.date) -> list[dict]:
    """Obviously fake deals so a layout screenshot is not mistaken for Salesforce."""
    y = today.year
    return [
        {"Name": "Exempelkund Alfa", "Amount": 800000, "StageName": "FAS 0", "Probability": 10,
         "CloseDate": (today + dt.timedelta(days=20)).isoformat(), "IsClosed": False, "IsWon": False,
         "OwnerName": "Darius Johansson"},
        {"Name": "Exempelkund Beta", "Amount": 1500000, "StageName": "FAS 1", "Probability": 25,
         "CloseDate": (today + dt.timedelta(days=10)).isoformat(), "IsClosed": False, "IsWon": False,
         "OwnerName": "Thomas Johansson"},
        {"Name": "Exempelkund Gamma", "Amount": 4200000, "StageName": "FAS 2", "Probability": 50,
         "CloseDate": (today - dt.timedelta(days=3)).isoformat(), "IsClosed": False, "IsWon": False,
         "OwnerName": "Joanna Johansson"},
        {"Name": "Exempelkund Delta", "Amount": 900000, "StageName": "FAS 3", "Probability": 75,
         "CloseDate": (today + dt.timedelta(days=5)).isoformat(), "IsClosed": False, "IsWon": False,
         "OwnerName": "Deon Johansson"},
        {"Name": "Exempelkund Vilande", "Amount": 3000000, "StageName": "Inactive", "Probability": 0,
         "CloseDate": f"{y}-06-01", "IsClosed": False, "IsWon": False, "OwnerName": "Darius Johansson"},
        {"Name": "Exempelkund Vunnen", "Amount": 600000, "StageName": "FAS 4", "Probability": 100,
         "CloseDate": f"{y}-03-15", "IsClosed": True, "IsWon": True, "OwnerName": "Thomas Johansson"},
        {"Name": "Exempelkund Förlorad", "Amount": 400000, "StageName": "Closed Lost", "Probability": 0,
         "CloseDate": f"{y}-02-02", "IsClosed": True, "IsWon": False, "OwnerName": "Deon Johansson"},
    ]


def _sample_tasks(today: dt.date) -> list[dict]:
    """A few synthetic tasks inside the current week. Not Salesforce data."""
    monday = today - dt.timedelta(days=today.weekday())
    span = max((today - monday).days, 0)
    people = ["Darius Johansson", "Thomas Johansson", "Joanna Johansson", "Deon Johansson"]
    rows = []
    for i, person in enumerate(people):
        calls = 6 + i
        for n in range(calls):
            rows.append({
                "OwnerName": person,
                "ActivityDate": (monday + dt.timedelta(days=n % (span + 1))).isoformat(),
                "Subject": "Samtal uppföljning",
                "TaskSubtype": "Call",
                "Status": "Completed",
            })
        for _n in range(4):
            rows.append({
                "OwnerName": person,
                "ActivityDate": monday.isoformat(),
                "Subject": "Annat samtal",
                "TaskSubtype": "Call",
                "Status": "Completed",
            })
        for n in range(10 + i):
            rows.append({
                "OwnerName": person,
                "ActivityDate": (monday + dt.timedelta(days=n % (span + 1))).isoformat(),
                "Subject": "Uppgift",
                "TaskSubtype": "Task",
                "Status": "Completed",
            })
    return rows


def _sample_visits(today: dt.date) -> list[dict]:
    monday = today - dt.timedelta(days=today.weekday())
    return [
        {"Date__c": monday.isoformat(), "Type__c": "Visit", "Who_did_the_visit_Select_All__c": "Darius Johansson"},
        {"Date__c": monday.isoformat(), "Type__c": "Visit", "Who_did_the_visit_Select_All__c": "Thomas Johansson"},
        {"Date__c": monday.isoformat(), "Type__c": "Visit", "Who_did_the_visit_Select_All__c": "Joanna Johansson"},
        {"Date__c": (monday + dt.timedelta(days=1)).isoformat(), "Type__c": "Teams Meeting",
         "Who_did_the_visit_Select_All__c": "Joanna Johansson"},
        {"Date__c": monday.isoformat(), "Type__c": "Visit", "Who_did_the_visit_Select_All__c": "Deon Johansson"},
    ]


@st.cache_data(ttl=900, show_spinner=False)
def _live_bundle(year: int):
    access, instance = get_session()
    opps = soql(
        access, instance,
        "SELECT Id, Name, Amount, StageName, Probability, CloseDate, IsClosed, IsWon, Owner.Name "
        "FROM Opportunity WHERE IsClosed = false OR CloseDate = THIS_YEAR",
    )
    tasks = soql(
        access, instance,
        "SELECT Id, Owner.Name, ActivityDate, Subject, TaskSubtype, Status "
        f"FROM Task WHERE ActivityDate >= {year}-01-01 AND ActivityDate <= {year}-12-31 AND ActivityDate != null",
    )
    visits = soql(
        access, instance,
        "SELECT Id, Date__c, Name, Type__c, Who_did_the_visit_Select_All__c "
        f"FROM Visit_Report__c WHERE Date__c >= {year}-01-01 AND Date__c <= {year}-12-31 AND Date__c != null",
    )
    flat_tasks = [{
        "OwnerName": _owner(t.get("Owner")),
        "ActivityDate": t.get("ActivityDate"),
        "Subject": t.get("Subject"),
        "TaskSubtype": t.get("TaskSubtype"),
        "Status": t.get("Status"),
    } for t in tasks]
    return _flatten_opps(opps), flat_tasks, visits


def load_crm(today: dt.date | None = None):
    """(opps, tasks, visits, status). status is live, sample, offline, or an error string."""
    today = today or dt.date.today()
    mode = connection()
    if mode in ("offline", "connect"):
        return [], [], [], mode
    if mode == "sample":
        return _sample_opps(today), _sample_tasks(today), _sample_visits(today), "sample"
    try:
        opps, tasks, visits = _live_bundle(today.year)
        return opps, tasks, visits, "live"
    except Exception as exc:
        return [], [], [], str(exc)


def activity_counts(tasks: list[dict], visits: list[dict], people: list[str], start: dt.date, end: dt.date,
                    salesperson: str) -> pd.DataFrame:
    """Strety counts for the selected dates. Visits exclude Teams-möten."""
    selected = [p for p in people if person_matches(p, salesperson)]
    rows = []
    for person in selected:
        call_n = dial_n = act_n = visit_n = 0
        for t in tasks:
            if not person_matches(t.get("OwnerName"), person):
                continue
            raw = t.get("ActivityDate")
            try:
                day = dt.date.fromisoformat(str(raw)[:10])
            except (TypeError, ValueError):
                continue
            if day < start or day > end:
                continue
            if is_msi(t.get("Subject"), t.get("TaskSubtype")):
                call_n += 1
            if is_dial(t.get("TaskSubtype")):
                dial_n += 1
            if is_completed(t.get("Status")):
                act_n += 1
        for v in visits:
            if (v.get("Type__c") or "") == "Teams Meeting":
                continue
            try:
                day = dt.date.fromisoformat(str(v.get("Date__c"))[:10])
            except (TypeError, ValueError):
                continue
            if day < start or day > end:
                continue
            attendees = [x.strip() for x in str(v.get("Who_did_the_visit_Select_All__c") or "").split(";") if x.strip()]
            if any(person_matches(a, person) for a in attendees):
                visit_n += 1
        rows.append({"Säljare": person.split(" ")[0], "Samtal": call_n, "Dials": dial_n,
                     "Aktiviteter": act_n, "Besök": visit_n})
    return pd.DataFrame(rows)
