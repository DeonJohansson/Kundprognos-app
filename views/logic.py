"""Pure calculations for the OptiNord report. No Streamlit, no I/O, no invented figures."""
from __future__ import annotations

import datetime as dt
import math
import re
from typing import Iterable, Mapping, Optional, Sequence

from views.constants import (
    ACTIVITIES_PER_DAY,
    CALLS_PER_DAY,
    DIALS_PER_DAY,
    MONTHS_SHORT,
    PIPELINE_EXCLUDED_OWNERS,
    SALESPEOPLE_ORDER,
    VISITS_PER_WEEK,
)

FAS_RE = re.compile(r"FAS\s*([0-4])", re.IGNORECASE)


def _missing(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return False


def sek(v, signed: bool = False) -> str:
    """Swedish amount: space as thousands separator, comma as decimal, mkr/tkr/kr."""
    if _missing(v):
        return "–"
    n = float(v)
    sign = ""
    if n < 0:
        sign = "−"
    elif signed and n > 0:
        sign = "+"
    a = abs(n)
    if a >= 1_000_000:
        body = f"{a / 1_000_000:,.2f} mkr"
    elif a >= 10_000:
        body = f"{int(round(a / 1000)):,.0f} tkr"
    elif a >= 1_000:
        body = f"{a / 1_000:,.1f} tkr"
    else:
        body = f"{int(round(a)):,.0f} kr"
    return sign + body.replace(",", "\u00a0").replace(".", ",")


def kr_int(v) -> str:
    """Whole kronor with a space as thousands separator. Zero stays 0, missing is –."""
    if _missing(v):
        return "–"
    n = int(round(float(v)))
    sign = "−" if n < 0 else ""
    return sign + f"{abs(n):,}".replace(",", "\u00a0")


def pct(v, digits: int = 1, signed: bool = False) -> str:
    if _missing(v):
        return "–"
    n = float(v)
    sign = ""
    if n < 0:
        sign = "−"
    elif signed and n > 0:
        sign = "+"
    fmt = f"{{:.{digits}f}}"
    return sign + fmt.format(abs(n)).replace(".", ",") + " %"


def pct_change(new, old) -> Optional[float]:
    """Percent change. None when the base is missing or zero — never a made-up 0."""
    if _missing(new) or _missing(old) or not old:
        return None
    return (float(new) - float(old)) / float(old) * 100


def blank(v) -> str:
    if _missing(v):
        return "–"
    text = str(v).strip()
    if text in ("", "None", "nan", "NaN", "<NA>"):
        return "–"
    return text


def month_values(m) -> list[float]:
    vals = list(m or [])
    vals = (vals + [None] * 12)[:12]
    return [0.0 if _missing(x) else float(x) for x in vals]


def row_total(r) -> float:
    return sum(month_values(r.get("m")))


def goal_of(r) -> float:
    if r.get("tg") is not None:
        return float(r["tg"])
    return float(r.get("mal") or 0) + float(r.get("inc") or 0)


def apply_overrides(rows: Sequence[Mapping], ovr: Optional[Mapping]) -> list[dict]:
    saved = (ovr or {}).get("rows") or {}
    out = []
    for r in rows:
        o = saved.get(r.get("id"))
        out.append({**r, **o} if o else dict(r))
    return out


def split_sales(rows: Sequence[Mapping], nya: Sequence[Mapping]) -> dict:
    """Named forecast customers, new customers, and the company total (invoice headers)."""
    named = sum(row_total(r) for r in rows)
    new = sum(row_total(r) for r in nya)
    return {"named": named, "new": new, "company": named + new}


def sales_by_person(rows: Sequence[Mapping]) -> dict[str, dict]:
    people: dict[str, dict] = {}
    for r in rows:
        name = (r.get("sal") or "").strip() or "–"
        bucket = people.setdefault(name, {"sales": 0.0, "goal": 0.0, "y25": 0.0, "months": [0.0] * 12})
        months = month_values(r.get("m"))
        bucket["sales"] += sum(months)
        bucket["months"] = [a + b for a, b in zip(bucket["months"], months)]
        bucket["goal"] += goal_of(r)
        bucket["y25"] += float(r.get("y25") or 0)
    return people


def ordered_names(found: Iterable[str]) -> list[str]:
    clean = []
    for n in found:
        text = blank(n)
        if text != "–" and text not in clean:
            clean.append(text)
    preferred = [n for n in SALESPEOPLE_ORDER if n in clean]
    rest = sorted(n for n in clean if n not in preferred and n != "Prospect")
    if "Prospect" in clean:
        rest.append("Prospect")
    # Management team stays selectable even if a name temporarily has no customers.
    for n in SALESPEOPLE_ORDER:
        if n not in preferred and n not in rest:
            preferred.append(n)
    return preferred + rest


def owner_by_customer(rows: Sequence[Mapping]) -> dict[str, str]:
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


def easter_sunday(year: int) -> dt.date:
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)


def swedish_public_holidays(year: int) -> set[dt.date]:
    easter = easter_sunday(year)
    holidays = {
        dt.date(year, 1, 1),
        dt.date(year, 1, 6),
        easter - dt.timedelta(days=2),
        easter,
        easter + dt.timedelta(days=1),
        dt.date(year, 5, 1),
        easter + dt.timedelta(days=39),
        easter + dt.timedelta(days=49),
        dt.date(year, 6, 6),
        dt.date(year, 12, 25),
        dt.date(year, 12, 26),
    }
    for d in range(20, 27):
        dd = dt.date(year, 6, d)
        if dd.weekday() == 5:
            holidays.add(dd)
            break
    for month, day_range in ((10, range(31, 32)), (11, range(1, 7))):
        for d in day_range:
            dd = dt.date(year, month, d)
            if dd.weekday() == 5:
                holidays.add(dd)
                break
    return holidays


def is_business_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in swedish_public_holidays(d.year)


def business_days_between(start: dt.date, end: dt.date) -> int:
    if end < start:
        return 0
    d = start
    count = 0
    while d <= end:
        if is_business_day(d):
            count += 1
        d += dt.timedelta(days=1)
    return count


def budget_through(monthly: Mapping, today: dt.date, key: str = "sales") -> tuple[float, float]:
    """(time-weighted budget through today, full-year budget). Months before today count in full.
    The current month is scaled by business days elapsed / the budget's own day count."""
    ytd = 0.0
    total = 0.0
    for m in range(1, 13):
        info = monthly.get(m) or monthly.get(str(m)) or {}
        amount = float(info.get(key) or 0)
        total += amount
        if m < today.month:
            ytd += amount
        elif m == today.month:
            days = float(info.get("days") or 0)
            if days <= 0:
                continue
            elapsed = business_days_between(dt.date(today.year, m, 1), today)
            ytd += amount * min(elapsed, days) / days
    return ytd, total


def tb_year(tb: Optional[Mapping], year: int) -> Optional[dict]:
    if not tb:
        return None
    doc = tb.get(f"y{year}")
    if not isinstance(doc, dict) or not doc.get("cats"):
        return None
    return doc


def tb_months(tb: Optional[Mapping], year: int) -> Optional[tuple[list[float], list[float]]]:
    """(net per month, GP/TB per month) from tb.json. None if that year was not synced."""
    doc = tb_year(tb, year)
    if not doc:
        return None
    net = [0.0] * 12
    gp = [0.0] * 12
    for cat in doc["cats"].values():
        for i in range(12):
            net[i] += float((cat.get("net") or [0] * 12)[i] or 0)
            gp[i] += float((cat.get("tb") or [0] * 12)[i] or 0)
    return net, gp


def np_figures(doc: Optional[Mapping], year: int, through_month: int) -> Optional[dict]:
    """YTD and current-month net profit from np.json.

    Returns None when the year is missing or any month in the year-to-date window
    has no NP. Percentages are recomputed from the sums, not averaged.
    NP% is NP divided by revenue (nettoomsättning). Month notes are returned
    for any month in the window that has a note.
    """
    if not doc or through_month < 1:
        return None
    block = doc.get(f"y{year}")
    if not isinstance(block, dict):
        return None
    months = block.get("months") or []
    if len(months) < through_month:
        return None
    window = list(months[:through_month])
    if any(not isinstance(month, Mapping) or month.get("np") is None for month in window):
        return None
    ytd = sum(float(month["np"]) for month in window)
    revenue = sum(float(month.get("revenue") or 0) for month in window)
    current = window[-1]
    month_np = float(current["np"])
    month_revenue = float(current.get("revenue") or 0)
    notes = []
    for month in window:
        text = month.get("note")
        if not text:
            continue
        label = str(month.get("month") or "").strip()
        notes.append(f"{label}: {text}" if label else str(text))
    return {
        "ytd_np": ytd,
        "ytd_pct": (ytd / revenue * 100) if revenue else None,
        "month_np": month_np,
        "month_pct": (month_np / month_revenue * 100) if month_revenue else None,
        "notes": notes,
        "updated_at": block.get("updatedAt") or doc.get("updatedAt"),
    }


def classify_stage(name: Optional[str]) -> tuple[str, Optional[int]]:
    """Return (inactive|lost|open|won|other, FAS number or None)."""
    text = (name or "").strip()
    low = text.lower()
    if low == "inactive":
        return "inactive", None
    if "closed lost" in low or low in {"förlorad", "stängd förlorad", "lost"}:
        return "lost", None
    m = FAS_RE.search(text)
    if m:
        n = int(m.group(1))
        return ("open" if n <= 3 else "won"), n
    return "other", None


def opportunity_bucket(stage: Optional[str], is_closed=None, is_won=None) -> str:
    kind, _n = classify_stage(stage)
    if kind == "inactive":
        return "inactive"
    if is_won is True or kind == "won":
        return "won"
    if kind == "lost" or (is_closed is True and is_won is not True):
        return "lost"
    if kind == "open":
        return "open"
    return "other"


def person_matches(owner: Optional[str], selected: Optional[str]) -> bool:
    if not selected or selected == "Alla":
        return True
    o = (owner or "").strip().lower()
    s = selected.strip().lower()
    if not o or not s:
        return False
    return o == s or o.startswith(s + " ") or s.startswith(o + " ")


def is_pipeline_excluded(name: Optional[str], excluded: Sequence[str] = PIPELINE_EXCLUDED_OWNERS) -> bool:
    """True when a pipeline owner matches the exclusion list.

    Comparison is case-insensitive. A list entry matches the full name or the
    first name, so "Joanna" matches "Joanna Johansson" and "Prospect Prospect"
    matches "Prospect".
    """
    raw = (name or "").strip().lower()
    if not raw:
        return False
    first = raw.split()[0]
    for item in excluded:
        needle = (item or "").strip().lower()
        if not needle:
            continue
        needle_first = needle.split()[0]
        if raw == needle or first == needle or first == needle_first:
            return True
        if raw.startswith(needle + " ") or needle.startswith(raw + " "):
            return True
    return False


def visits_per_week(name: str, weekly: Optional[Mapping] = None) -> float:
    """Weekly visit target from dashboard_config, otherwise the Strety default of 6.

    Thomas is stored as 8 in weekly_visit_target. Names match on the full name
    or the first name, so 'Thomas' finds 'Thomas Johansson'.
    """
    weekly = weekly or {}
    raw = (name or "").strip()
    low = raw.lower()
    for key, value in weekly.items():
        label = str(key).strip()
        key_low = label.lower()
        if key_low == low or key_low.startswith(low + " ") or low.startswith(key_low + " "):
            return float(value)
    return float(VISITS_PER_WEEK)


def scaled_targets(start: dt.date, end: dt.date, visits_per_week_value: Optional[float] = None) -> dict:
    days = business_days_between(start, end)
    per_week = VISITS_PER_WEEK if visits_per_week_value is None else float(visits_per_week_value)
    return {
        "days": days,
        "calls": CALLS_PER_DAY * days,
        "dials": DIALS_PER_DAY * days,
        "activities": ACTIVITIES_PER_DAY * days,
        "visits": per_week * (days / 5 if days else 0),
    }


def is_msi(subject, subtype) -> bool:
    return (subtype or "").strip().lower() == "call" and str(subject or "").lower().startswith("samtal")


def is_dial(subtype) -> bool:
    return (subtype or "").strip().lower() == "call"


def is_completed(status) -> bool:
    return (status or "").strip().lower() == "completed"


def gap_same_period(ds: Optional[Mapping], year: int, owners: Optional[Mapping[str, str]] = None,
                    salesperson: str = "Alla") -> Optional[float]:
    """Sum of YTD cells for the same calendar span the GAP sync stored.

    None if the year is absent. A salesperson filter keeps only customers linked
    to that person in the forecast file. 'Alla' keeps every customer.
    """
    if not ds or not ds.get("cells") or not ds.get("years"):
        return None
    years = list(ds["years"])
    if year not in years:
        return None
    yi = years.index(year)
    numbers = [str(c[0]).strip() for c in ds.get("customers") or []]
    total = 0.0
    matched = False
    for c, _k, y, _f, t in ds["cells"]:
        if y != yi:
            continue
        if salesperson and salesperson != "Alla":
            nr = numbers[c] if c < len(numbers) else ""
            if (owners or {}).get(nr) != salesperson:
                continue
        total += float(t or 0)
        matched = True
    if salesperson and salesperson != "Alla" and not matched:
        return 0.0
    return total


def gap_actions(ds: Optional[Mapping], owners: Mapping[str, str], salesperson: str, limit: int = 8) -> list[dict]:
    """Customers with lost or decreased categories in the same-period view, largest first."""
    if not ds or not ds.get("customers") or not ds.get("cells"):
        return []
    years = list(ds["years"])
    today = str(ds.get("today") or "")
    try:
        year = int(today[:4])
    except ValueError:
        year = years[-1]
    if year not in years or years.index(year) == 0:
        return []
    yi = years.index(year)
    # (customer, category, year) -> ytd amount. Sparse, so prior-year 'ever' is any earlier ytd > 0.
    ytd: dict[tuple[int, int, int], float] = {}
    ever = set()
    for c, k, y, _f, t in ds["cells"]:
        ytd[(c, k, y)] = ytd.get((c, k, y), 0.0) + float(t or 0)
        if y < yi and t and t > 0:
            ever.add((c, k))
    per: dict[int, dict] = {}
    n_cats = len(ds.get("categories") or [])
    for c in range(len(ds["customers"])):
        for k in range(n_cats):
            cur = ytd.get((c, k, yi), 0.0)
            prev = ytd.get((c, k, yi - 1), 0.0)
            had = (c, k) in ever
            lost = cur <= 0 and had and prev > 0
            down = cur > 0 and had and prev > 0 and cur < prev * 0.7
            if not (lost or down):
                continue
            rec = per.setdefault(c, {"lost": 0.0, "down": 0.0, "lost_n": 0, "down_n": 0})
            if lost:
                rec["lost"] += prev
                rec["lost_n"] += 1
            else:
                rec["down"] += prev - cur
                rec["down_n"] += 1
    rows = []
    for c, rec in per.items():
        cust = ds["customers"][c]
        nr = str(cust[0]).strip()
        sal = owners.get(nr, "")
        if salesperson and salesperson != "Alla" and sal != salesperson:
            continue
        rows.append({
            "Kund": blank(str(cust[1]).strip() if len(cust) > 1 else nr),
            "Säljare": sal or "–",
            "Tappat": rec["lost"],
            "Minskat": rec["down"],
            "Kategorier": rec["lost_n"] + rec["down_n"],
        })
    rows.sort(key=lambda r: -(r["Tappat"] + r["Minskat"]))
    return rows[:limit]


def month_labels() -> list[str]:
    """Short month names. The current month is partial; the page caption says so."""
    return list(MONTHS_SHORT)


def push_opportunities(records: Sequence[Mapping], today: dt.date, salesperson: str, limit: int = 8) -> list[dict]:
    """Open FAS 0–3 opportunities whose close date has passed or falls within 30 days."""
    horizon = today + dt.timedelta(days=30)
    rows = []
    for rec in records:
        if opportunity_bucket(rec.get("StageName"), rec.get("IsClosed"), rec.get("IsWon")) != "open":
            continue
        owner = rec.get("OwnerName") or ""
        if not person_matches(owner, salesperson):
            continue
        close = rec.get("CloseDate")
        if isinstance(close, str):
            try:
                close_d = dt.date.fromisoformat(close[:10])
            except ValueError:
                close_d = None
        elif isinstance(close, dt.date):
            close_d = close
        else:
            close_d = None
        if close_d is None or close_d > horizon:
            continue
        amount = float(rec.get("Amount") or 0)
        prob = rec.get("Probability")
        weighted = None if _missing(prob) else amount * float(prob) / 100
        rows.append({
            "Affär": blank(rec.get("Name")),
            "Säljare": owner or "–",
            "Stadium": blank(rec.get("StageName")),
            "Belopp": amount,
            "Viktat": weighted,
            "Stängs": close_d.isoformat(),
            "Försenad": close_d < today,
        })
    rows.sort(key=lambda r: (not r["Försenad"], -r["Belopp"]))
    return rows[:limit]
