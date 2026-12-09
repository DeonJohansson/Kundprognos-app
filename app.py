"""OptiNord-Dashboard — en rapport, fyra sidor, samma utseende.

Sidor:
    Översikt                 – views/oversikt.py
    Försäljning och kunder   – views/forsaljning.py
    Pipeline och aktivitet   – views/pipeline.py   (url /salesforce, oförändrad callback)
    GAP-analys               – views/gap_analys.py

Lösenord och datakällor är oförändrade. APP_PASSWORD och GITHUB_TOKEN ligger i Secrets.
"""
import hmac
import os

import streamlit as st

from views.logic import is_pipeline_excluded
from views.repo_io import clear_cached_data, salesperson_names
from views.theme import inject

st.set_page_config(page_title="OptiNord-Dashboard", page_icon="📊", layout="wide", initial_sidebar_state="expanded")
inject()

try:
    if "APP_PASSWORD" in st.secrets:
        os.environ.setdefault("APP_PASSWORD", str(st.secrets["APP_PASSWORD"]))
except Exception:
    pass


def check_password():
    pw = os.environ.get("APP_PASSWORD")
    if not pw:
        st.error("APP_PASSWORD saknas i appens Secrets.")
        st.stop()
    if st.session_state.get("auth_ok"):
        return
    st.title("OptiNord-Dashboard")
    st.caption("Ledningsrapport")
    with st.form("login"):
        given = st.text_input("Lösenord", type="password")
        if st.form_submit_button("Logga in"):
            if hmac.compare_digest(given, pw):
                st.session_state["auth_ok"] = True
                st.rerun()
            st.error("Fel lösenord.")
    st.stop()


check_password()

def _on_pipeline_page() -> bool:
    path = str(st.context.url or "").split("?", 1)[0].rstrip("/")
    return path.endswith("/salesforce")


names = salesperson_names()
with st.sidebar:
    st.markdown("<p class='on-brand'>OptiNord-Dashboard</p>", unsafe_allow_html=True)
    st.caption("Ledningsrapport")
    seller_options = ["Alla", *names]
    if _on_pipeline_page():
        seller_options = [n for n in seller_options if n == "Alla" or not is_pipeline_excluded(n)]
        # Keep the shared choice for the other pages. Pipeline cannot show these owners.
        current = st.session_state.get("salesperson")
        if current not in seller_options:
            st.session_state["salesperson_held"] = current
            st.session_state["salesperson"] = "Alla"
    else:
        held = st.session_state.pop("salesperson_held", None)
        if held in seller_options and st.session_state.get("salesperson") == "Alla":
            st.session_state["salesperson"] = held
    st.selectbox("Säljare", seller_options, key="salesperson",
                 help="Gäller alla sidor. Varje säljare ser sina egna kunder, sin pipeline och sina aktiviteter.")
    st.selectbox("Jag är", ["— välj —", *names], key="actor",
                 help="Namnet skrivs i ändringsloggen när du sparar säljare eller mål.")
    if st.button("Uppdatera data", width="stretch"):
        clear_cached_data()
        st.rerun()

HERE = os.path.dirname(os.path.abspath(__file__))
V = os.path.join(HERE, "views")
pages = [
    st.Page(os.path.join(V, "oversikt.py"), title="Översikt", icon="📊", url_path="oversikt", default=True),
    st.Page(os.path.join(V, "forsaljning.py"), title="Försäljning och kunder", icon="🧾", url_path="forsaljning"),
    st.Page(os.path.join(V, "pipeline.py"), title="Pipeline och aktivitet", icon="🎯", url_path="salesforce"),
    st.Page(os.path.join(V, "gap_analys.py"), title="GAP-analys", icon="🧩", url_path="gap-analys"),
]
st.navigation(pages).run()
