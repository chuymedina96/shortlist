"""Application tracking: which applications went out when, and what came of them.

Weeks run Monday to Sunday in the app's time zone (America/Chicago), so "this week" matches the calendar on
your wall, not a rolling 7 days.
"""
from collections import Counter
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

SENT = ("applied", "interviewing", "offer", "rejected")  # every status that means the application went out
HEARD = ("interviewing", "offer", "rejected")
QUIET_DAYS = 14  # most teams answer within two weeks or never

# How an application was submitted, grouped from the job's source.
VIA = {"greenhouse": "Greenhouse", "ashby": "Ashby", "lever": "Lever", "workday": "Workday",
       "smartrecruiters": "SmartRecruiters", "manual": "Added by hand"}
WHERE = {"home": "chicago", "city": "other-city"}  # anything else that starts with remote- is remote


def via_of(kind):
    return kind if kind in VIA else "boards"


def where_of(region):
    return WHERE.get(region, "remote" if (region or "").startswith("remote") else "other")


def week_start(d):
    return d - timedelta(days=d.weekday())


def parse_day(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def resolve_range(params, today):
    """Turn the period controls into an inclusive (from, to, label) date range. None bounds = open-ended."""
    if wk := parse_day(params.get("week")):
        start = week_start(wk)
        return start, start + timedelta(days=6), f"Week of {start:%b} {start.day}"
    lo, hi = parse_day(params.get("from")), parse_day(params.get("to"))
    if lo or hi:
        if lo and hi and lo > hi:
            lo, hi = hi, lo
        return lo, hi, "Custom range"
    this_week = week_start(today)
    period = params.get("period") or "this_week"
    if period == "today":
        return today, today, "Today"
    if period == "last_week":
        start = this_week - timedelta(days=7)
        return start, start + timedelta(days=6), "Last week"
    if period == "7d":
        return today - timedelta(days=6), today, "Last 7 days"
    if period == "30d":
        return today - timedelta(days=29), today, "Last 30 days"
    if period == "month":
        return today.replace(day=1), today, f"{today:%B}"
    if period == "all":
        return None, None, "All time"
    return this_week, this_week + timedelta(days=6), "This week"


def previous_range(lo, hi):
    """The same-length window right before (lo, hi), for 'vs last week' style comparisons."""
    if not (lo and hi):
        return None
    n = (hi - lo).days + 1
    return lo - timedelta(days=n), lo - timedelta(days=1)


def filter_jobs(qs, p, today):
    """One person's applications (a Match queryset), with every filter except the time period. The period is applied in Python so the weekly chart can show all weeks."""
    qs = qs.filter(status__in=SENT, applied_at__isnull=False)
    if statuses := [s for s in (p.get("status") or "").split(",") if s in SENT]:
        qs = qs.filter(status__in=statuses)
    if p.get("track") in ("tech", "adjacent"):
        qs = qs.filter(track=p["track"])
    if p.get("tier") in ("safe", "target", "reach", "skip"):
        t = p["tier"]
        qs = qs.filter(Q(ai_tier=t) | (Q(ai_tier="") & Q(quick_tier=t)))
    if p.get("pay") == "1":
        qs = qs.filter(job__salary_max__isnull=False)
    flag = p.get("flag")
    if flag == "due":
        qs = qs.filter(status="applied", follow_up_on__lte=today)
    elif flag == "quiet":
        cutoff = timezone.now() - timedelta(days=QUIET_DAYS)
        qs = qs.filter(status="applied", applied_at__lte=cutoff)
    elif flag == "heard":
        qs = qs.filter(status__in=HEARD)
    if q := (p.get("q") or "").strip():
        qs = qs.filter(Q(job__title__icontains=q) | Q(job__company__icontains=q) | Q(notes__icontains=q))
    jobs = list(qs.select_related("job", "job__source"))
    if via := p.get("via"):
        jobs = [j for j in jobs if via_of(j.job.source.kind) == via]
    if where := p.get("where"):
        jobs = [j for j in jobs if where_of(j.region) == where]
    return jobs


def local_day(j):
    return timezone.localtime(j.applied_at).date()


def in_range(d, lo, hi):
    return (lo is None or d >= lo) and (hi is None or d <= hi)


def summarize(jobs):
    by = Counter(j.status for j in jobs)
    total = len(jobs)
    heard = sum(by[s] for s in HEARD)
    return {"total": total, "waiting": by["applied"], "interviewing": by["interviewing"], "offer": by["offer"],
            "rejected": by["rejected"], "heard": heard,
            "heard_rate": round(100 * heard / total) if total else None,
            "interview_rate": round(100 * (by["interviewing"] + by["offer"]) / total) if total else None}


def weekly(jobs, today, weeks=12):
    """Applications per Monday-start week for the last `weeks` weeks, oldest first, empty weeks included."""
    first = week_start(today) - timedelta(days=7 * (weeks - 1))
    counts, heard = Counter(), Counter()
    for j in jobs:
        d = local_day(j)
        if d >= first:
            counts[week_start(d)] += 1
            heard[week_start(d)] += j.status in HEARD
    return [{"start": (first + timedelta(days=7 * i)).isoformat(),
             "end": (first + timedelta(days=7 * i + 6)).isoformat(),
             "count": counts[first + timedelta(days=7 * i)],
             "heard": heard[first + timedelta(days=7 * i)]} for i in range(weeks)]


def daily(jobs, lo, hi):
    """Per-day counts across a bounded range of up to 31 days, empty days included."""
    if not (lo and hi) or (hi - lo).days > 30:
        return []
    c = Counter(local_day(j) for j in jobs)
    return [{"day": (lo + timedelta(days=i)).isoformat(), "count": c[lo + timedelta(days=i)]}
            for i in range((hi - lo).days + 1)]


def facets(jobs):
    """How many applications each filter value would show (within the current period)."""
    return {"status": dict(Counter(j.status for j in jobs)),
            "via": dict(Counter(via_of(j.job.source.kind) for j in jobs)),
            "where": dict(Counter(where_of(j.region) for j in jobs))}


def streak(all_days, today):
    """Consecutive days, ending today or yesterday, with at least one application sent."""
    days, n = set(all_days), 0
    d = today if today in all_days else today - timedelta(days=1)
    while d in days:
        n, d = n + 1, d - timedelta(days=1)
    return n
