"""Shared targets and the Salesforce callback. No secrets and no network."""

# Strety activity targets. Same number for every salesperson.
CALLS_PER_DAY = 8          # Tasks: TaskSubtype Call and Subject like Samtal%
DIALS_PER_DAY = 20         # Tasks: TaskSubtype Call
ACTIVITIES_PER_DAY = 40    # Tasks: Status Completed
VISITS_PER_WEEK = 6        # Visit_Report__c

# The deployed app is optinord-kundprognos-2026. The old default host omitted "-2026".
DEFAULT_SF_REDIRECT_URI = "https://optinord-kundprognos-2026.streamlit.app/salesforce"

SALESPEOPLE_ORDER = ["Darius", "Thomas", "Joanna", "Deon"]

# Left out of Pipeline och aktivitet only. Match is case-insensitive on the
# full name or the first name, so "Joanna" also matches "Joanna Johansson"
# and "Prospect Prospect" also matches "Prospect".
PIPELINE_EXCLUDED_OWNERS = [
    "Joanna",
    "Prospect Prospect",
    "Bonnie",
    "Fokus",
    "Nicco",
]

MONTHS_SV = ["Januari", "Februari", "Mars", "April", "Maj", "Juni",
             "Juli", "Augusti", "September", "Oktober", "November", "December"]
MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "Maj", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dec"]
