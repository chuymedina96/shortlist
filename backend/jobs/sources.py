"""Pull jobs from public, official job feeds and turn them into one shape.

Every feed here is meant to be read by programs: the Greenhouse, Lever and Ashby
"job board" APIs that companies publish their own openings through, Remotive's public
API, and Hacker News' monthly "Who is hiring?" thread through Algolia's HN API.
LinkedIn and Indeed have no public feed and ban accounts that scrape them, so jobs
from there come in through "Add a job" (paste the link and the description).
"""
import html
import re
import threading
import time
from datetime import datetime, timezone as dt_tz

from urllib.parse import urlparse

import requests

UA = {"User-Agent": "Shortlist/0.1 (personal job search tool)"}
TIMEOUT = 60


# Refresh reads boards 8 at a time, which sent ~30 Himalayas and ~12 Jobicy searches at once and got
# most of them rejected with 429. Calls to these hosts are spaced out, and a 429 is retried after the
# wait the site asks for.
MIN_INTERVAL = {"himalayas.app": 2.0, "jobicy.com": 2.0, "www.arbeitnow.com": 1.0, "www.getonbrd.com": 1.0}
_host_locks, _host_last = {}, {}
_locks_guard = threading.Lock()


def _polite(url):
    host = urlparse(url).netloc
    gap = MIN_INTERVAL.get(host) or (0.5 if host.endswith(".myworkdayjobs.com") else None)
    if not gap:
        return
    with _locks_guard:
        lock = _host_locks.setdefault(host, threading.Lock())
    with lock:
        wait = _host_last.get(host, 0) + gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _host_last[host] = time.monotonic()


def get_json(url, retries=4):
    for attempt in range(retries + 1):
        _polite(url)
        r = requests.get(url, headers=UA, timeout=TIMEOUT)
        if r.status_code == 429 and attempt < retries:
            try:
                delay = float(r.headers.get("Retry-After", ""))
            except ValueError:
                delay = 5 * 2 ** attempt
            time.sleep(min(max(delay, 1), 60))
            continue
        r.raise_for_status()
        return r.json()


_TAG = re.compile(r"<[^>]+>")
_BLOCK = re.compile(r"</?(p|div|br|li|ul|ol|h\d|tr)[^>]*>", re.I)


def to_text(raw):
    """HTML (sometimes escaped twice, as Greenhouse sends it) to readable plain text."""
    if not raw:
        return ""
    s = html.unescape(html.unescape(raw))
    s = _BLOCK.sub("\n", s)
    s = re.sub(r"<li[^>]*>", "\n• ", s)
    s = _TAG.sub("", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t ]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


_MONEY = re.compile(r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d)?\s?[kK])\s*(?:-|–|—|to)\s*\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d)?\s?[kK])")


def _money(v):
    v = v.replace(",", "").replace(" ", "")
    return int(float(v[:-1]) * 1000) if v[-1] in "kK" else int(v)


# "$18 - $22 per hour", "$20.50/hr", "$25 an hour", "$30 hourly"
_HOURLY = re.compile(r"\$\s?(\d{1,3}(?:\.\d{1,2})?)(?:\s*(?:-|–|—|to)\s*\$?\s?(\d{1,3}(?:\.\d{1,2})?))?\s*"
                     r"(?:/\s*h(?:ou)?r\b|per\s+hour|an\s+hour|hourly|/\s*hour)", re.I)
HOURS_PER_YEAR = 2080  # 40 hours x 52 weeks


def parse_salary(*texts):
    """First USD pay range found, as yearly numbers. '$140,000 - $180,000' and '$236K – $289K' as written;
    hourly rates like '$18 - $22 per hour' are kept as written in the text but annualized (x2080) in the numbers,
    so a low hourly job still counts as under your salary floor."""
    for t in texts:
        if not t:
            continue
        m = _MONEY.search(t)
        if m:
            lo, hi = _money(m.group(1)), _money(m.group(2))
            if 20_000 <= lo <= hi <= 2_000_000:
                return m.group(0).strip(), lo, hi
        h = _HOURLY.search(t)
        if h:
            lo = float(h.group(1))
            hi = float(h.group(2)) if h.group(2) else lo
            if 8 <= lo <= hi <= 400:
                return h.group(0).strip(), round(lo * HOURS_PER_YEAR), round(hi * HOURS_PER_YEAR)
    return "", None, None


def _iso(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt_tz.utc)


def _ms(v):
    try:
        return datetime.fromtimestamp(int(v) / 1000, tz=dt_tz.utc)
    except (TypeError, ValueError):
        return None


def looks_remote(*parts):
    return any(p and re.search(r"\bremote\b|anywhere|work from home|distributed", p, re.I) for p in parts)


# ---------- one function per feed; each yields plain dicts ----------

def greenhouse(slug, name):
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    for j in data.get("jobs", []):
        desc = to_text(j.get("content"))
        loc = (j.get("location") or {}).get("name", "")
        offices = ", ".join(o.get("name", "") for o in j.get("offices") or [])
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=str(j["id"]), company=j.get("company_name") or name, title=j.get("title", ""),
                   location=loc or offices, remote=looks_remote(loc, offices, j.get("title")),
                   url=j.get("absolute_url", ""), description=desc, salary_text=sal, salary_min=lo, salary_max=hi,
                   posted_at=_iso(j.get("first_published") or j.get("updated_at")))


def lever(slug, name):
    for j in get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json"):
        cats = j.get("categories") or {}
        lists = "\n\n".join(f"{x.get('text', '')}\n{to_text(x.get('content'))}" for x in j.get("lists") or [])
        desc = "\n\n".join(filter(None, [j.get("descriptionPlain"), lists, j.get("additionalPlain")]))
        rng = j.get("salaryRange") or {}
        if rng.get("min") and rng.get("interval", "per-year-salary") == "per-year-salary":
            sal, lo, hi = f"${rng['min']:,} – ${rng.get('max', rng['min']):,}", rng["min"], rng.get("max")
        else:
            sal, lo, hi = parse_salary(j.get("additionalPlain"), desc)
        loc = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        yield dict(external_id=j["id"], company=name, title=j.get("text", ""), location=loc,
                   remote=j.get("workplaceType") == "remote" or looks_remote(loc), url=j.get("hostedUrl", ""),
                   description=desc, salary_text=sal, salary_min=lo, salary_max=hi, posted_at=_ms(j.get("createdAt")))


def ashby(slug, name):
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        comp = (j.get("compensation") or {}).get("compensationTierSummary") or ""
        desc = j.get("descriptionPlain") or to_text(j.get("descriptionHtml"))
        sal, lo, hi = parse_salary(comp, desc)
        loc = ", ".join(filter(None, [j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []]))
        yield dict(external_id=j["id"], company=name, title=j.get("title", ""), location=loc,
                   # isRemote is also set on hybrid jobs; workplaceType is the honest field.
                   remote=j.get("workplaceType") == "Remote" or (not j.get("workplaceType") and bool(j.get("isRemote")))
                   or looks_remote(loc),
                   url=j.get("jobUrl", ""), description=desc, salary_text=sal or comp[:200], salary_min=lo,
                   salary_max=hi, posted_at=_iso(j.get("publishedAt")))


def remotive(slug, name):
    """Remotive asks for a link back to them and at most 4 calls a day; refresh.py enforces the limit."""
    data = get_json(f"https://remotive.com/api/remote-jobs?category={slug}")
    for j in data.get("jobs", []):
        desc = to_text(j.get("description"))
        sal, lo, hi = parse_salary(j.get("salary"), desc)
        yield dict(external_id=str(j["id"]), company=j.get("company_name", ""), title=j.get("title", ""),
                   location=j.get("candidate_required_location", "") or "Remote", remote=True, url=j.get("url", ""),
                   description=desc, salary_text=sal or (j.get("salary") or "")[:200], salary_min=lo, salary_max=hi,
                   posted_at=_iso(j.get("publication_date")))


def hn(slug, name):
    """Top-level comments on the latest 'Ask HN: Who is hiring?' thread. First line is 'Company | Role | Place | ...'."""
    hits = get_json("https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=10")["hits"]
    thread = next((h for h in hits if h.get("title", "").startswith("Ask HN: Who is hiring?")), None)
    if not thread:
        return
    tree = get_json(f"https://hn.algolia.com/api/v1/items/{thread['objectID']}")
    for c in tree.get("children", []):
        raw = c.get("text") or ""
        if not raw:
            continue
        first = to_text(re.split(r"<p>", raw, maxsplit=1)[0]).strip()
        parts = [p.strip() for p in first.split("|") if p.strip()]
        if len(parts) < 2:
            continue
        place = next((p for p in parts[1:] if looks_remote(p) or re.search(r",|\b(NYC|SF|USA|US|Chicago|onsite|hybrid)\b", p, re.I)), "")
        desc = to_text(raw)
        sal, lo, hi = parse_salary(desc)
        # "Company | Role | Place | ..." -> the part that names a role, not the whole line.
        role = next((p for p in parts[1:] if re.search(r"engineer|developer|devops|sre|programmer|architect", p, re.I)),
                    parts[1])
        yield dict(external_id=str(c["id"]), company=parts[0][:160], title=role[:300], location=place[:300],
                   remote=looks_remote(first), url=f"https://news.ycombinator.com/item?id={c['id']}", description=desc,
                   salary_text=sal, salary_min=lo, salary_max=hi, posted_at=_iso(c.get("created_at")))


# ---------- global remote job boards. Each asks to be credited with a link back; every job links to its listing.

def remoteok(slug, name):
    data = get_json(f"https://remoteok.com/api?tag={slug}")
    for j in data[1:]:  # first item is the terms notice
        desc = to_text(j.get("description"))
        lo, hi = j.get("salary_min") or None, j.get("salary_max") or None
        sal = f"${lo:,} – ${hi:,}" if lo and hi else ""
        yield dict(external_id=str(j["id"]), company=j.get("company", ""), title=j.get("position", ""),
                   location=j.get("location") or "Remote", remote=True, url=j.get("url", ""), description=desc,
                   salary_text=sal, salary_min=lo, salary_max=hi, posted_at=_iso(j.get("date")))


def himalayas(slug, name):
    """Search results come 20 a page; read up to 5 pages per search term."""
    for page in range(1, 6):
        jobs = get_json(f"https://himalayas.app/jobs/api/search?q={requests.utils.quote(slug)}&page={page}").get("jobs", [])
        for j in jobs:
            where = ", ".join(j.get("locationRestrictions") or []) or "Anywhere"
            lo, hi = j.get("minSalary"), j.get("maxSalary")
            yearly = j.get("salaryPeriod") in (None, "annual") and j.get("currency") in (None, "USD")
            yield dict(external_id=j.get("guid") or j["applicationLink"], company=j.get("companyName", ""),
                       title=j.get("title", ""), location=f"Remote: {where}", remote=True,
                       url=j.get("applicationLink") or j.get("guid"), description=to_text(j.get("description")),
                       salary_text=f"${lo:,} – ${hi:,}" if lo and hi and yearly else "",
                       salary_min=lo if yearly else None, salary_max=hi if yearly else None, posted_at=_ms(int(j["pubDate"]) * 1000) if j.get("pubDate") else None)
        if len(jobs) < 20:
            break


def jobicy(slug, name):
    for j in get_json(f"https://jobicy.com/api/v2/remote-jobs?count=50&tag={slug}").get("jobs", []):
        desc = to_text(j.get("jobDescription"))
        lo, hi = j.get("annualSalaryMin"), j.get("annualSalaryMax")
        usd = j.get("salaryCurrency") in (None, "USD")
        yield dict(external_id=str(j["id"]), company=j.get("companyName", ""), title=to_text(j.get("jobTitle", "")),
                   location=f"Remote: {j.get('jobGeo') or 'Anywhere'}", remote=True, url=j.get("url", ""),
                   description=desc, salary_text=f"${int(lo):,} – ${int(hi):,}" if lo and hi and usd else "",
                   salary_min=int(lo) if lo and usd else None, salary_max=int(hi) if hi and usd else None,
                   posted_at=_iso(j.get("pubDate")))


def workingnomads(slug, name):
    for j in get_json("https://www.workingnomads.com/api/exposed_jobs/"):
        if j.get("category_name") != slug:
            continue
        desc = to_text(j.get("description"))
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=j["url"], company=j.get("company_name", ""), title=j.get("title", ""),
                   location=f"Remote: {j.get('location') or 'Anywhere'}", remote=True, url=j["url"], description=desc,
                   salary_text=sal, salary_min=lo, salary_max=hi, posted_at=_iso(j.get("pub_date")))


def weworkremotely(slug, name):
    import xml.etree.ElementTree as ET
    r = requests.get(f"https://weworkremotely.com/categories/{slug}.rss", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    for item in ET.fromstring(r.content).iter("item"):
        t = lambda tag: (item.findtext(tag) or "").strip()
        company, _, title = t("title").partition(": ")
        desc = to_text(t("description"))
        sal, lo, hi = parse_salary(desc)
        posted = None
        try:
            from email.utils import parsedate_to_datetime
            posted = parsedate_to_datetime(t("pubDate"))
        except (TypeError, ValueError):
            pass
        yield dict(external_id=t("guid") or t("link"), company=company, title=title or company,
                   location=f"Remote: {t('region') or 'Anywhere'}", remote=True, url=t("link"), description=desc,
                   salary_text=sal, salary_min=lo, salary_max=hi, posted_at=posted)


def workable(slug, name):
    data = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true")
    for j in data.get("jobs", []):
        loc = ", ".join(filter(None, [j.get("city"), j.get("state"), j.get("country")]))
        desc = to_text(j.get("description"))
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=j["shortcode"], company=data.get("name") or name, title=j.get("title", ""),
                   location=("Remote: " + loc) if j.get("telecommuting") else loc, remote=bool(j.get("telecommuting")),
                   url=j.get("url") or j.get("shortlink", ""), description=desc, salary_text=sal, salary_min=lo,
                   salary_max=hi, posted_at=_iso(j.get("published_on")))


# ---------- aggregators that need your own free key (see README). Skipped when the key isn't set.

def adzuna(slug, name):
    """slug = 'search words|city[|any]' (city empty = nationwide). Adzuna gathers listings from many US job sites."""
    from django.conf import settings
    if not (settings.ADZUNA_APP_ID and settings.ADZUNA_APP_KEY):
        raise MissingKey("ADZUNA_APP_ID / ADZUNA_APP_KEY not set")
    # slug = 'search words|city|any' — the optional third part keeps part-time, temporary and seasonal listings.
    what, where, mode = (slug.split("|") + ["", ""])[:3]
    params = {"app_id": settings.ADZUNA_APP_ID, "app_key": settings.ADZUNA_APP_KEY, "what": what,
              "results_per_page": 50, "max_days_old": 30, "sort_by": "date"}
    if mode != "any":
        params["full_time"] = 1
    if where:
        params["where"], params["distance"] = where, 40
    r = requests.get("https://api.adzuna.com/v1/api/jobs/us/search/1", params=params, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    for j in r.json().get("results", []):
        loc = (j.get("location") or {}).get("display_name", "")
        desc = to_text(j.get("description"))
        lo, hi = j.get("salary_min"), j.get("salary_max")
        real_pay = lo and hi and j.get("salary_is_predicted") in ("0", 0, None)
        yield dict(external_id=str(j["id"]), company=(j.get("company") or {}).get("display_name", ""),
                   title=to_text(j.get("title", "")), location=loc, remote=looks_remote(loc, j.get("title"), desc[:300]),
                   url=j.get("redirect_url", ""), description=desc,
                   salary_text=f"${int(lo):,} – ${int(hi):,}" if real_pay else "", salary_min=int(lo) if real_pay else None,
                   salary_max=int(hi) if real_pay else None, posted_at=_iso(j.get("created")))


def usajobs(slug, name):
    """Federal jobs. slug = search keyword."""
    from django.conf import settings
    if not (settings.USAJOBS_API_KEY and settings.USAJOBS_EMAIL):
        raise MissingKey("USAJOBS_API_KEY / USAJOBS_EMAIL not set")
    r = requests.get("https://data.usajobs.gov/api/search", params={"Keyword": slug, "ResultsPerPage": 250},
                     headers={"Host": "data.usajobs.gov", "User-Agent": settings.USAJOBS_EMAIL,
                              "Authorization-Key": settings.USAJOBS_API_KEY}, timeout=TIMEOUT)
    r.raise_for_status()
    for item in r.json().get("SearchResult", {}).get("SearchResultItems", []):
        j = item.get("MatchedObjectDescriptor", {})
        pay = (j.get("PositionRemuneration") or [{}])[0]
        yearly = pay.get("RateIntervalCode") in ("PA", "Per Year")
        lo = int(float(pay["MinimumRange"])) if yearly and pay.get("MinimumRange") else None
        hi = int(float(pay["MaximumRange"])) if yearly and pay.get("MaximumRange") else None
        details = (j.get("UserArea") or {}).get("Details") or {}
        desc = "\n\n".join(filter(None, [details.get("JobSummary"), details.get("MajorDuties") and "\n".join(details["MajorDuties"]),
                                          j.get("QualificationSummary")]))
        loc = j.get("PositionLocationDisplay", "")
        yield dict(external_id=j.get("PositionID") or item.get("MatchedObjectId"), company=j.get("OrganizationName", ""),
                   title=j.get("PositionTitle", ""), location=loc,
                   remote=bool(details.get("RemoteIndicator")) or looks_remote(loc), url=j.get("PositionURI", ""),
                   description=desc, salary_text=f"${lo:,} – ${hi:,}" if lo and hi else "", salary_min=lo, salary_max=hi,
                   posted_at=_iso(j.get("PublicationStartDate")))


def getonbrd(slug, name):
    """Get on Board: the big Latin American tech job board. slug = category. Salaries are monthly USD."""
    for page in range(1, 6):
        d = get_json(f"https://www.getonbrd.com/api/v0/categories/{slug}/jobs?per_page=100&page={page}"
                     "&expand=%5B%22company%22%5D")
        for j in d.get("data", []):
            a = j["attributes"]
            company = (((a.get("company") or {}).get("data") or {}).get("attributes") or {}).get("name", "")
            countries = ", ".join(a.get("countries") or [])
            remote = bool(a.get("remote")) or a.get("remote_modality") == "fully_remote"
            zone = "Remote: " + (countries or "Latin America") if remote else countries or "Latin America"
            desc = "\n\n".join(to_text(a.get(f)) for f in ("functions", "description", "desirable", "benefits") if a.get(f))
            lo, hi = a.get("min_salary"), a.get("max_salary")
            lo, hi = (lo * 12 if lo else None), (hi * 12 if hi else None)  # monthly -> yearly
            yield dict(external_id=j["id"], company=company, title=a.get("title", ""), location=zone, remote=remote,
                       url=f"https://www.getonbrd.com/jobs/{j['id']}", description=desc,
                       salary_text=f"${lo:,} – ${hi:,} /yr (from monthly)" if lo and hi else "", salary_min=lo,
                       salary_max=hi, posted_at=_ms(a["published_at"] * 1000) if a.get("published_at") else None)
        if page >= d.get("meta", {}).get("total_pages", 1):
            break


def arbeitnow(slug, name):
    """Arbeitnow: Europe-wide job board with a free public API. Only remote roles are kept; slug = pages to read."""
    for page in range(1, int(slug or 5) + 1):
        d = get_json(f"https://www.arbeitnow.com/api/job-board-api?page={page}")
        for j in d.get("data", []):
            if not j.get("remote"):
                continue
            desc = to_text(j.get("description"))
            sal, lo, hi = parse_salary(desc)
            where = j.get("location") or "Europe"
            yield dict(external_id=j["slug"], company=j.get("company_name", ""), title=j.get("title", ""),
                       location=f"Remote: {where}", remote=True, url=j.get("url", ""), description=desc,
                       salary_text=sal, salary_min=lo, salary_max=hi,
                       posted_at=_ms(int(j["created_at"]) * 1000) if j.get("created_at") else None)
        if not d.get("links", {}).get("next"):
            break


def _rss_items(url):
    import xml.etree.ElementTree as ET
    _polite(url)
    r = requests.get(url, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    return list(ET.fromstring(r.content).iter("item"))


def _rss_date(text):
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(text) if text else None
    except (TypeError, ValueError):
        return None


def pythonorg(slug, name):
    """python.org/jobs RSS. Title is 'Role, Company'; the description starts with the location."""
    for it in _rss_items("https://www.python.org/jobs/feed/rss/"):
        t = lambda tag: (it.findtext(tag) or "").strip()
        role, _, company = t("title").rpartition(", ")
        raw = t("description")
        where = raw.split("<", 1)[0].strip()
        desc = to_text(raw)
        remote = looks_remote(where, desc[:400])
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=t("guid") or t("link"), company=company or "Python.org listing", title=role or t("title"),
                   location=f"Remote: {where}" if remote else where, remote=remote, url=t("link"), description=desc,
                   salary_text=sal, salary_min=lo, salary_max=hi, posted_at=_rss_date(t("pubDate")))


def jobspresso(slug, name):
    """Jobspresso: curated remote jobs (RSS). dc:creator holds 'Company<br>⚲ Location'."""
    DC = "{http://purl.org/dc/elements/1.1/}creator"
    for it in _rss_items("https://jobspresso.co/feed/?post_type=job_listing"):
        t = lambda tag: (it.findtext(tag) or "").strip()
        company, _, where = html.unescape(t(DC)).partition("<br>")
        where = where.replace("⚲", "").strip() or "Anywhere"
        desc = to_text(t("description"))
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=t("guid") or t("link"), company=company.strip(), title=t("title"),
                   location=f"Remote: {where}", remote=True, url=t("link"), description=desc,
                   salary_text=sal, salary_min=lo, salary_max=hi, posted_at=_rss_date(t("pubDate")))


class MissingKey(Exception):
    pass



# ---------- more company job-board systems (added 2026-11-22) ----------
# Big ATSs host thousands of postings per company, so these read only titles that look like
# Chuy's target roles and fetch full descriptions for at most a few dozen of them per refresh.
ROLE_HINT = re.compile(
    r"devops|devsecops|site reliability|\bsre\b|cloud|platform|infrastructure|software (?:engineer|developer)|"
    r"full[- ]?stack|front[- ]?end|back[- ]?end|web developer|react|python|javascript|node|support|customer success|"
    r"implementation|solutions? (?:engineer|consultant)|systems? (?:engineer|administrator|admin)|linux|automation|"
    r"\bnoc\b|network operations|technical account|integration engineer|release", re.I)
WD_QUERIES = ["devops", "site reliability", "cloud engineer", "software engineer", "developer",
              "technical support", "customer support", "systems administrator", "platform engineer"]
DETAIL_CAP = 40


def _post_json(url, body, retries=3):
    for attempt in range(retries + 1):
        _polite(url)
        r = requests.post(url, json=body, headers={**UA, "Accept": "application/json"}, timeout=TIMEOUT)
        if r.status_code == 429 and attempt < retries:
            time.sleep(min(5 * 2 ** attempt, 60))
            continue
        r.raise_for_status()
        return r.json()


def workday(slug, name):
    """Workday career sites. slug = 'tenant|wdN|site', e.g. 'motorolasolutions|wd5|Careers'."""
    tenant, wd, site = slug.split("|")
    host = f"https://{tenant}.{wd}.myworkdayjobs.com"
    api = f"{host}/wday/cxs/{tenant}/{site}"
    company = name if name and "|" not in name else tenant.replace("-", " ").title()
    picked = {}
    for q in WD_QUERIES:
        for offset in (0, 20):
            posts = _post_json(f"{api}/jobs", {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": q}).get("jobPostings") or []
            for p in posts:
                if p.get("externalPath") and ROLE_HINT.search(p.get("title", "")):
                    picked.setdefault(p["externalPath"], p)
            if len(posts) < 20:
                break
    for path, p in list(picked.items())[:DETAIL_CAP]:
        try:
            d = get_json(f"{api}{path}")
        except Exception:
            continue
        info = d.get("jobPostingInfo") or {}
        company = re.sub(r"^\d+\s+", "", (d.get("hiringOrganization") or {}).get("name") or "") or company
        desc = to_text(info.get("jobDescription"))
        loc = info.get("location") or p.get("locationsText", "")
        extra = ", ".join(info.get("additionalLocations") or [])
        remote = "remote" in (info.get("remoteType") or "").lower() or looks_remote(loc, extra, info.get("title"))
        where = ", ".join(filter(None, [loc, extra]))
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=info.get("jobReqId") or path, company=company, title=info.get("title") or p.get("title", ""),
                   location=f"Remote: {where}" if remote else where, remote=remote,
                   url=info.get("externalUrl") or f"{host}/{site}{path}", description=desc, salary_text=sal,
                   salary_min=lo, salary_max=hi, posted_at=_iso(info.get("startDate")))


def smartrecruiters(slug, name):
    """SmartRecruiters public postings API. slug = the company identifier, e.g. 'Intelerad'."""
    from urllib.parse import quote
    base = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    first = get_json(f"{base}?limit=100")
    posts = {p["id"]: p for p in first.get("content", [])}
    if first.get("totalFound", 0) > 100:
        posts = {}
        for q in WD_QUERIES:
            for p in get_json(f"{base}?limit=100&q={quote(q)}").get("content", []):
                posts[p["id"]] = p
    picked = [p for p in posts.values() if ROLE_HINT.search(p.get("name", ""))][:DETAIL_CAP]
    for p in picked:
        try:
            d = get_json(p.get("ref") or f"{base}/{p['id']}")
        except Exception:
            continue
        sec = (d.get("jobAd") or {}).get("sections") or {}
        desc = to_text("\n".join((sec.get(k) or {}).get("text", "") for k in
                                 ("companyDescription", "jobDescription", "qualifications", "additionalInformation")))
        loc = p.get("location") or {}
        where = loc.get("fullLocation") or ", ".join(filter(None, [loc.get("city"), loc.get("region"), loc.get("country")]))
        remote = bool(loc.get("remote")) or looks_remote(where, p.get("name"))
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=str(p["id"]), company=(p.get("company") or {}).get("name") or name, title=p.get("name", ""),
                   location=f"Remote: {where}" if remote else where, remote=remote,
                   url=d.get("postingUrl") or f"https://jobs.smartrecruiters.com/{slug}/{p['id']}", description=desc,
                   salary_text=sal, salary_min=lo, salary_max=hi, posted_at=_iso(p.get("releasedDate")))


def gem(slug, name):
    """Gem job boards (jobs.gem.com/<slug>)."""
    for j in get_json(f"https://api.gem.com/job_board/v0/{slug}/job_posts/"):
        desc = j.get("content_plain") or to_text(j.get("content"))
        where = (j.get("location") or {}).get("name", "")
        remote = (j.get("location_type") or "") == "remote" or looks_remote(where, j.get("title"))
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=j["id"], company=name if name != slug else slug.replace("-", " ").title(), title=j.get("title", ""),
                   location=f"Remote: {where}" if remote else where, remote=remote, url=j.get("absolute_url", ""),
                   description=desc, salary_text=sal, salary_min=lo, salary_max=hi,
                   posted_at=_iso(j.get("first_published_at") or j.get("created_at")))


def rippling(slug, name):
    """Rippling ATS boards (ats.rippling.com/<slug>). Titles and locations only; no description in the list."""
    merged, page = {}, 0
    while page < 20:
        d = get_json(f"https://ats.rippling.com/api/v2/board/{slug}/jobs?page={page}")
        for j in d.get("items", []):
            m = merged.setdefault(j["id"], {"j": j, "locs": [], "remote": False})
            for l in j.get("locations") or []:
                m["locs"].append(l.get("name", ""))
                m["remote"] |= (l.get("workplaceType") or "") == "REMOTE"
        page += 1
        if page >= int(d.get("totalPages") or 1):
            break
    for jid, m in merged.items():
        j, where = m["j"], ", ".join(dict.fromkeys(filter(None, m["locs"])))
        remote = m["remote"] or looks_remote(where, j.get("name"))
        dept = (j.get("department") or {}).get("name", "")
        yield dict(external_id=jid, company=name if name != slug else slug.replace("-", " ").title(), title=j.get("name", ""),
                   location=f"Remote: {where}" if remote else where, remote=remote, url=j.get("url", ""),
                   description=f"Department: {dept}" if dept else "", salary_text="", salary_min=None, salary_max=None,
                   posted_at=None)


def breezy(slug, name):
    """Breezy HR boards (<slug>.breezy.hr). Titles, locations and salary text; no description in the list."""
    for j in get_json(f"https://{slug}.breezy.hr/json"):
        loc = j.get("location") or {}
        where = loc.get("name", "")
        remote = bool(loc.get("is_remote")) or looks_remote(where, j.get("name"))
        sal, lo, hi = parse_salary(j.get("salary") or "")
        yield dict(external_id=j["id"], company=(j.get("company") or {}).get("name") or name, title=j.get("name", ""),
                   location=f"Remote: {where}" if remote else where, remote=remote, url=j.get("url", ""),
                   description=f"Department: {j.get('department') or ''}\nSalary: {j.get('salary') or ''}".strip(),
                   salary_text=sal or (j.get("salary") or ""), salary_min=lo, salary_max=hi, posted_at=_iso(j.get("published_date")))


# ---------- more public feeds (added 2026-11-22) ----------

def remotefirstjobs(slug, name):
    """Remote First Jobs RSS. Title is 'Role at Company'."""
    for it in _rss_items("https://remotefirstjobs.com/rss/jobs.rss"):
        t = lambda tag: (it.findtext(tag) or "").strip()
        role, _, company = t("title").rpartition(" at ")
        desc = to_text(t("description"))
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=t("guid") or t("link"), company=company or "Remote First Jobs listing", title=role or t("title"),
                   location="Remote", remote=True, url=t("link"), description=desc, salary_text=sal, salary_min=lo,
                   salary_max=hi, posted_at=_rss_date(t("pubDate")))


def vuejobs(slug, name):
    """VueJobs RSS: front-end roles. The description holds 'Employer:' and 'Location:' lines."""
    for it in _rss_items("https://vuejobs.com/feed"):
        t = lambda tag: (it.findtext(tag) or "").strip()
        raw = to_text(t("description"))
        company = (re.search(r"Employer:\s*(.+)", raw) or [None, ""])[1].strip()
        where = (re.search(r"Location:\s*(.+)", raw) or [None, ""])[1].strip()
        remote = looks_remote(where, t("title"))
        yield dict(external_id=t("guid") or t("link"), company=company or "VueJobs listing", title=t("title"),
                   location=f"Remote: {where}" if remote else where, remote=remote, url=t("link"), description=raw,
                   salary_text="", salary_min=None, salary_max=None, posted_at=_rss_date(t("pubDate")))


def cryptojobslist(slug, name):
    """CryptoJobsList RSS. dc:creator is the company; a custom <location> tag lists countries."""
    for it in _rss_items("https://cryptojobslist.com/jobs.rss"):
        t = lambda tag: (it.findtext(tag) or "").strip()
        company = next((c.text or "" for c in it if c.tag.endswith("creator")), "").strip()
        where = next((c.text or "" for c in it if c.tag.endswith("location")), "").strip()
        desc = to_text(t("description"))
        remote = looks_remote(where, t("title"), desc[:300])
        sal, lo, hi = parse_salary(desc)
        yield dict(external_id=t("guid") or t("link"), company=company or "CryptoJobsList listing", title=t("title"),
                   location=f"Remote: {where}" if remote else where, remote=remote, url=t("link"), description=desc,
                   salary_text=sal, salary_min=lo, salary_max=hi, posted_at=_rss_date(t("pubDate")))


def devitjobs(slug, name):
    """DevITjobs XML job feed. slug = 'us' or 'uk'."""
    import xml.etree.ElementTree as ET
    url = f"https://devitjobs.{slug or 'us'}/job_feed.xml"
    _polite(url)
    r = requests.get(url, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    for j in ET.fromstring(r.content).iter("job"):
        t = lambda tag: (j.findtext(tag) or "").strip()
        where = ", ".join(filter(None, [t("city"), t("region"), t("country")]))
        mode = t("location")
        remote = looks_remote(mode, t("title")) or "remote" in mode.lower()
        desc = to_text(t("description"))
        sal, lo, hi = parse_salary(desc, f"${t('salary_min') or t('salaryMin')} - ${t('salary_max') or t('salaryMax')}")
        yield dict(external_id=t("id") or j.get("id"), company=t("company") or t("company_name") or "DevITjobs listing",
                   title=t("title") or t("name"), location=f"Remote: {where}" if remote else where, remote=remote,
                   url=t("url") or t("link"), description=desc, salary_text=sal, salary_min=lo, salary_max=hi,
                   posted_at=_iso(t("pubdate") or t("date") or t("published")))



def hnjobs(slug, name):
    """Hacker News job posts (mostly YC startups, 'Company (YC W20) is hiring ...') from the last 60 days, via Algolia."""
    since = int(time.time()) - 60 * 86400
    page = 0
    while page < 5:
        d = get_json(f"https://hn.algolia.com/api/v1/search_by_date?tags=job&hitsPerPage=100&page={page}"
                     f"&numericFilters=created_at_i>{since}")
        for h in d.get("hits", []):
            title = h.get("title") or ""
            m = re.match(r"(.+?)\s*(?:\((?:YC|S\d|W\d)[^)]*\))?\s+(?:is\s+)?hiring\b[:\s-]*(.*)", title, re.I)
            company, role = (m.group(1).strip(), m.group(2).strip() or title) if m else ("HN job post", title)
            desc = to_text(h.get("story_text") or "")
            url = h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}"
            remote = looks_remote(title, desc[:600])
            sal, lo, hi = parse_salary(title, desc)
            yield dict(external_id=h["objectID"], company=company[:120], title=role[:300], location="Remote" if remote else "",
                       remote=remote, url=url, description=f"{title}\n\n{desc}".strip(), salary_text=sal, salary_min=lo,
                       salary_max=hi, posted_at=_ms(int(h.get("created_at_i", 0)) * 1000) if h.get("created_at_i") else None)
        page += 1
        if page >= int(d.get("nbPages") or 1):
            break


FETCHERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "remotive": remotive, "hn": hn,
            "remoteok": remoteok, "himalayas": himalayas, "jobicy": jobicy, "workingnomads": workingnomads,
            "weworkremotely": weworkremotely, "workable": workable, "adzuna": adzuna, "usajobs": usajobs, "getonbrd": getonbrd,
            "arbeitnow": arbeitnow, "pythonorg": pythonorg, "jobspresso": jobspresso,
            "workday": workday, "smartrecruiters": smartrecruiters, "gem": gem, "rippling": rippling, "breezy": breezy,
            "remotefirstjobs": remotefirstjobs, "vuejobs": vuejobs, "cryptojobslist": cryptojobslist, "devitjobs": devitjobs, "hnjobs": hnjobs}
FEEDS = {"hnjobs", "remotefirstjobs", "vuejobs", "cryptojobslist", "devitjobs", "pythonorg", "jobspresso", "arbeitnow", "getonbrd", "remotive", "hn", "remoteok", "himalayas", "jobicy", "workingnomads", "weworkremotely", "adzuna", "usajobs"}
ATS = {"greenhouse", "lever", "ashby", "workable", "workday", "smartrecruiters", "gem", "rippling", "breezy"}
# Boards that cost dozens of requests per company: read at most every 6 hours, like the public feeds.
SLOW_ATS = {"workday", "smartrecruiters"}

BOARD_URL = [
    (re.compile(r"greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)"), "greenhouse"),
    (re.compile(r"jobs\.lever\.co/([\w-]+)"), "lever"),
    (re.compile(r"jobs\.ashbyhq\.com/([\w.-]+)"), "ashby"),
    (re.compile(r"apply\.workable\.com/(?!j/|api/)([\w-]+)"), "workable"),
    (re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/(?!oneclick-ui)([\w-]+)"), "smartrecruiters"),
    (re.compile(r"jobs\.gem\.com/([\w-]+)"), "gem"),
    (re.compile(r"ats\.rippling\.com/(?!api/)([\w-]+)"), "rippling"),
    (re.compile(r"\b([\w-]+)\.breezy\.hr"), "breezy"),
]
_WORKDAY = re.compile(r"\b([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?(?!wday/)([\w-]+)")
_ANY_BOARD = re.compile(r"(?:boards|job-boards)\.greenhouse\.io/[\w-]+|jobs\.lever\.co/[\w-]+|jobs\.ashbyhq\.com/[\w.-]+|"
                        r"apply\.workable\.com/[\w-]+|(?:jobs|careers)\.smartrecruiters\.com/[\w-]+|jobs\.gem\.com/[\w-]+|"
                        r"ats\.rippling\.com/[\w-]+|[\w-]+\.breezy\.hr|[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?[\w-]+")


def board_links(text):
    """Every company board linked from a posting: how Shortlist finds companies nobody told it about."""
    return {parsed for m in _ANY_BOARD.finditer(text or "") if (parsed := parse_board_url(m.group(0)))}


def parse_board_url(url):
    """'https://jobs.ashbyhq.com/linear' -> ('ashby', 'linear'). None if it's not a board we can read."""
    m = _WORKDAY.search(url or "")
    if m and m.group(3) not in ("job", "jobs", "wday"):
        return "workday", "|".join(m.groups())
    for rx, kind in BOARD_URL:
        m = rx.search(url or "")
        if m and m.group(1) not in ("v1", "boards", "embed"):
            return kind, m.group(1)
    return None
