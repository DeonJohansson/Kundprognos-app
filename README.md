# OptiNord-Dashboard

En Streamlit-rapport för ledningsgruppen. Ett lösenord, en sidomeny, samma utseende på alla sidor.

| Sida | Kod | Innehåll |
|---|---|---|
| Översikt | `views/oversikt.py` | Försäljning i år och denna månad, GP, NP-platshållare, månadsgraf, säljare, att göra |
| Försäljning och kunder | `views/forsaljning.py` | Kundprognos, nya kunder, ändringslogg, månad mot budget |
| Pipeline och aktivitet | `views/pipeline.py` | Salesforce-pipeline och Strety-aktivitet (`/salesforce`) |
| GAP-analys | `views/gap_analys.py` | Kategorimatris, gap-lista, kategorier, TB% |

Koden innehåller ingen kunddata. Datan läses från det privata repot `DeonJohansson/Kundprognos-2026` (`data.json`, `gap_report.json`, `tb.json`, `dashboard_config.json`). Manuella ändringar av säljare och mål skrivs till `overrides.json` i samma repo.

```toml
APP_PASSWORD = "…"
GITHUB_TOKEN = "github_pat_…"        # Kundprognos-2026, Contents: Read and write

[dashboard]
GITHUB_TOKEN = "…"                   # gist för Salesforce-token
GIST_ID = "…"
SALESFORCE_CONSUMER_KEY = "…"
SALESFORCE_CONSUMER_SECRET = "…"
# Valfritt. Saknas värdet används https://optinord-kundprognos-2026.streamlit.app/salesforce
SALESFORCE_REDIRECT_URI = "…"
```

Säljaren i sidomenyn filtrerar alla sidor. **Jag är** är namnet som skrivs i ändringsloggen.
