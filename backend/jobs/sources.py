"""Pull jobs from public, official job feeds and turn them into one shape.

Every feed here is meant to be read by programs: the Greenhouse, Lever and Ashby
"job board" APIs that companies publish their own openings through, Remotive's public
API, and Hacker News' monthly "Who is hiring?" thread through Algolia's HN API.
LinkedIn and Indeed have no public feed and ban accounts that scrape them, so jobs
from there come in through "Add a job" (paste the link and the description).
"""
import html
import re
from datetime import datetime, timezone as dt_tz

import requests

UA = {"User-Agent": "Shortlist/0.1 (personal job search tool)"}
TIMEOUT = 60


def get_json(url):
    r = requests.get(url, headers=UA, timeout=TIMEOUT)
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


def parse_salary(*texts):
    """First yearly USD range found, e.g. '$140,000 - $180,000' or '$236K – $289K'. Hourly rates are ignored."""
    for t in texts:
        if not t:
            continue
        m = _MONEY.search(t)
        if m:
            lo, hi = _money(m.group(1)), _money(m.group(2))
            if 20_000 <= lo <= hi <= 2_000_000:
                return m.group(0).strip(), lo, hi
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
    """slug = 'search words|city' (city empty = nationwide). Adzuna gathers listings from many US job sites."""
    from django.conf import settings
    if not (settings.ADZUNA_APP_ID and settings.ADZUNA_APP_KEY):
        raise MissingKey("ADZUNA_APP_ID / ADZUNA_APP_KEY not set")
    what, _, where = slug.partition("|")
    params = {"app_id": settings.ADZUNA_APP_ID, "app_key": settings.ADZUNA_APP_KEY, "what": what,
              "results_per_page": 50, "max_days_old": 30, "sort_by": "date", "full_time": 1}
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


class MissingKey(Exception):
    pass


FETCHERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "remotive": remotive, "hn": hn,
            "remoteok": remoteok, "himalayas": himalayas, "jobicy": jobicy, "workingnomads": workingnomads,
            "weworkremotely": weworkremotely, "workable": workable, "adzuna": adzuna, "usajobs": usajobs, "getonbrd": getonbrd}
FEEDS = {"getonbrd", "remotive", "hn", "remoteok", "himalayas", "jobicy", "workingnomads", "weworkremotely", "adzuna", "usajobs"}
ATS = {"greenhouse", "lever", "ashby", "workable"}

BOARD_URL = [
    (re.compile(r"greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)"), "greenhouse"),
    (re.compile(r"jobs\.lever\.co/([\w-]+)"), "lever"),
    (re.compile(r"jobs\.ashbyhq\.com/([\w.-]+)"), "ashby"),
    (re.compile(r"apply\.workable\.com/(?!j/|api/)([\w-]+)"), "workable"),
]
_ANY_BOARD = re.compile(r"(?:boards|job-boards)\.greenhouse\.io/[\w-]+|jobs\.lever\.co/[\w-]+|jobs\.ashbyhq\.com/[\w.-]+|"
                        r"apply\.workable\.com/[\w-]+")


def board_links(text):
    """Every company board linked from a posting: how Shortlist finds companies nobody told it about."""
    return {parsed for m in _ANY_BOARD.finditer(text or "") if (parsed := parse_board_url(m.group(0)))}


def parse_board_url(url):
    """'https://jobs.ashbyhq.com/linear' -> ('ashby', 'linear'). None if it's not a board we can read."""
    for rx, kind in BOARD_URL:
        m = rx.search(url or "")
        if m and m.group(1) not in ("v1", "boards", "embed"):
            return kind, m.group(1)
    return None
