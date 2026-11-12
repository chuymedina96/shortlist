"""The free first pass. No AI, no cost: decides which of thousands of postings deserve a closer look.

For every job it answers, in plain words you can see on the card:
  1. Is the title one of the roles you want?             (English or Spanish titles)
  2. Can you work it? Home city, your other cities, or remote somewhere you're open to.
  3. How senior is it compared with you? (the title and the years it asks for)
  4. How many of the tools it asks for do you know?
  5. Is it salaried, full time, and paying in your range?
and turns that into a 0–100 match, a tier (safe / target / reach / skip), a region and a short list of reasons.
"""
import re
from datetime import timedelta

from django.utils import timezone

# ---------- roles ----------

# Generic words that don't tell role families apart (English and Spanish).
_GENERIC = {"engineer", "engineering", "developer", "senior", "sr", "junior", "jr", "lead", "staff", "principal", "ii",
            "iii", "iv", "i", "the", "and", "of", "mid", "level", "ingeniero", "ingeniera", "desarrollador",
            "desarrolladora", "de"}
_SYNONYMS = {
    "site reliability": ["site reliability", "sre", "reliability", "confiabilidad"],
    "devops": ["devops", "dev ops", "devsecops"],
    "full stack": ["full stack", "full-stack", "fullstack"],
    "backend": ["backend", "back-end", "back end"],
    "frontend": ["frontend", "front-end", "front end"],
    "infrastructure": ["infrastructure", "infra", "infraestructura"],
    "platform": ["platform", "plataforma"],
    "cloud": ["cloud", "nube"],
    "release": ["release", "build and release", "build & release"],
    "software": ["software", "swe"],
    "python": ["python", "django"],
    "ai": ["ai", "ml", "llm", "machine learning", "genai", "agents?", "agentic", "applied ai", "ai/ml"],
    "forward deployed": ["forward deployed", "forward-deployed", "deployed", "deployment", "fde"],
}
# A matched role phrase only counts when the title is an engineering job.
_ENG_TITLE = re.compile(r"\b(engineer|engineering|developer|sre|devops|programmer|architect|ingenier[oa]|"
                        r"desarrollador[a]?|programador[a]?|dev)\b", re.I)
# Never your job, whatever else the title says.
_NOT_FOR_YOU = re.compile(
    r"\b(director|directora|vice president|vp|head of|chief|intern|internship|practicante|pasant[ií]a|becario|"
    r"recruit\w*|reclutador\w*|sales|ventas|account executive|marketing|designer|dise[ñn]ador\w*|counsel|attorney|"
    r"legal|paralegal|accountant|nurse|physician|teacher|sales engineer|customer success|support engineer|"
    r"research scientist|phd|trainer|tutor|annotat\w*|rater|evaluator|mechanical|electrical|civil|chemical|"
    r"structural|hardware|firmware|manufacturing engineer|process engineer|quality engineer|test technician|"
    r"field service|freelance)\b", re.I)
_MANAGER = re.compile(r"\b(manager|gerente)\b", re.I)
# Federal job titles don't say "engineer": IT Specialist (SYSADMIN), (APPSW), (CLOUD)... count the technical ones.
_GOV_IT = re.compile(r"\b(it|information technology) specialist\b.*\b(sysadmin|appsw|cloud|devops|infosec|netwo\w*|"
                     r"datamgt|enterprise architecture)\b", re.I)
# Needs a security clearance you'd have to already hold.
_CLEARANCE = re.compile(r"\b(active|current)?\s*(secret|top secret|ts/sci|ts sci|ts)\b[^.\n]{0,25}\bclearance\b|"
                        r"\bclearance\b[^.\n]{0,30}\b(required|must|active)\b", re.I)
# You want a salaried, full-time job.
_NOT_SALARIED = re.compile(r"\b(contract|contractor|contract-to-hire|c2h|part[- ]time|temporary|temp|hourly|"
                           r"internship|fixed[- ]term|per hour|/ ?hr|/ ?hour|1099|w2 contract|consultant|"
                           r"medio tiempo|por proyecto)\b", re.I)

LEVEL_WORDS = [  # checked in order, first hit wins
    (5, re.compile(r"\b(principal|distinguished|fellow)\b", re.I)),
    (4, re.compile(r"\b(staff|lead|l[ií]der|architect|arquitect[oa])\b", re.I)),
    (2, re.compile(r"\b(semi[- ]?senior|ssr|mid[- ]?level|mid)\b", re.I)),
    (3, re.compile(r"\b(senior|sr\.?|iii|level 3)\b", re.I)),
    (1, re.compile(r"\b(junior|jr\.?|associate|entry|new grad|graduate|apprentice|trainee|i)\b", re.I)),
]

# ---------- tools ----------

TECH = ["llm", "rag", "openai", "langchain", "pytorch", "aws", "gcp", "google cloud", "azure", "kubernetes", "k8s",
        "docker", "terraform", "ansible", "jenkins", "github actions", "gitlab", "circleci", "argo", "argocd", "helm",
        "prometheus", "grafana", "datadog", "splunk", "python", "golang", "go", "bash", "shell", "javascript",
        "typescript", "node", "react", "react native", "django", "java", "rust", "ruby", "rails", "postgres",
        "postgresql", "mysql", "redis", "kafka", "linux", "openshift", "eks", "ecs", "lambda", "cloudformation",
        "pulumi", "ci/cd", "observability", "nginx", "istio", "vault", "sql", "fastify", "rancher", "cloudwatch",
        "c++", "c#", ".net", "scala", "spark", "airflow", "snowflake", "graphql", "elasticsearch", "php", "laravel",
        "vue", "angular", "spring", "kotlin", "swift"]
_ALIASES = {"k8s": "kubernetes", "postgresql": "postgres", "golang": "go", "google cloud": "gcp", "argocd": "argo",
            "shell": "bash"}
_TECH_RX = re.compile(r"(?<![\w])(" + "|".join(re.escape(t) for t in sorted(TECH, key=len, reverse=True) if t != "go")
                      + r")(?![\w])")
# "go" is too common an English word; only count it in a list of languages or as golang.
_GO_RX = re.compile(r"\b(golang|go \(golang\)|in go\b|go,|go and|go or)\b")

# ---------- places ----------

_STATES = ("alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|"
           "illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|"
           "mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|"
           "north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|"
           "utah|vermont|virginia|washington|west virginia|wisconsin|wyoming")
_ANYWHERE = re.compile(r"\b(anywhere|worldwide|global|globally|distributed|international|any ?where in the world|"
                       r"cualquier lugar|todo el mundo)\b", re.I)
_US = re.compile(r"\b(us|usa|u\.s\.a?\.?|united states|estados unidos|americas|north america|nyc|sf|bay area|"
                 r"san francisco|seattle|austin|boston|los angeles|denver|chicago|atlanta|miami|dc|" + _STATES
                 + r")\b|,\s?[A-Z]{2}\b", re.I)
LATAM = re.compile(r"\b(latam|latin america|am[eé]rica latina|latinoam[eé]rica|south america|sudam[eé]rica|"
                   r"central america|centroam[eé]rica|mexico|m[eé]xico|cdmx|guadalajara|monterrey|brazil|brasil|"
                   r"s[aã]o paulo|argentina|buenos aires|colombia|bogot[aá]|medell[ií]n|chile|santiago|peru|per[uú]|"
                   r"lima|uruguay|montevideo|costa rica|ecuador|guatemala|panam[aá]|dominican|bolivia|paraguay|"
                   r"venezuela|el salvador|honduras|nicaragua)\b", re.I)
_PLACEISH = re.compile(r"[a-z]{3,}", re.I)
_REMOTE_WORDS = re.compile(r"\b(remote|remoto|remota|remotely|fully|full|hybrid|h[ií]brido|only|friendly|travel|"
                           r"required|first|time ?zones?|location|work from home|wfh|based|in|or|and|the|of|ok|"
                           r"optional|flexible|not|listed|en|y|o)\b", re.I)
_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-|–|to|a)?\s*(?:\d{1,2})?\s*\+?\s*(?:years|yrs|años|anos)\b[^.\n]{0,60}?"
                    r"(?:experience|exp\b|experiencia)", re.I)

_CITY_ALIASES = {
    "chicago": r"chicago|\bIL\b|illinois",
    "new york": r"new york|\bnyc\b|\bNY\b|brooklyn|manhattan",
    "los angeles": r"los angeles|\bLA\b|santa monica|culver city|playa vista|pasadena|el segundo|irvine",
    "san francisco": r"san francisco|\bSF\b|bay area|oakland|palo alto|mountain view|san jose",
}

REGION_LABELS = {"home": "Home city", "city": "Your cities", "remote-us": "Remote · US", "remote-latam": "Remote · LATAM",
                 "remote-world": "Remote · Worldwide", "remote-other": "Remote · other country", "elsewhere": "Elsewhere"}


def _norm_tech(t):
    return _ALIASES.get(t, t)


def tech_in(text):
    low = text.lower()
    found = {_ALIASES.get(t, t) for t in _TECH_RX.findall(low)}
    if _GO_RX.search(low):
        found.add("go")
    return found


def role_phrases(target_roles):
    """'Site Reliability Engineer' -> one regex of the phrases a matching title must contain (whole words only,
    so 'ai' doesn't match 'maintain')."""
    phrases = set()
    for role in target_roles:
        words = [w for w in re.split(r"[\s/,]+", role.lower()) if w and w not in _GENERIC]
        core = " ".join(words)
        if not core:
            continue
        hit = next((syn for key, syn in _SYNONYMS.items() if key == core or key in core.split(" ") or key in core
                    or core in syn), None)
        phrases.update(hit or [re.escape(core)])
    if not phrases:
        return None
    return re.compile(r"(?<![\w])(" + "|".join(sorted(phrases, key=len, reverse=True)) + r")(?![\w])", re.I)


def title_level(title):
    for lvl, rx in LEVEL_WORDS:
        if rx.search(title):
            return lvl
    return 2


def your_level(years):
    # Titles inflate: "Senior" usually means 5-8 years, so 5 years is mid-level on paper.
    return 1 if years < 2 else 2 if years < 6 else 3 if years < 10 else 4


def years_required(desc):
    nums = [int(m.group(1)) for m in _YEARS.finditer(desc or "") if 0 < int(m.group(1)) <= 15]
    return min(nums) if nums else None


def _city_rx(city):
    c = city.strip().lower()
    return re.compile(_CITY_ALIASES.get(c, re.escape(c)), re.I) if c else None


def near_home(job, profile):
    rx = _city_rx(profile.home_city or "")
    return bool(rx and rx.search(job.location or ""))


def near_target_city(job, profile):
    """The first of your other cities this job is in, or None."""
    return next((c for c in profile.target_cities or [] if (rx := _city_rx(c)) and rx.search(job.location or "")), None)


def remote_region(loc):
    """Who a remote job is open to: 'us', 'latam', 'world' or 'other' (residents of some other country)."""
    if _US.search(loc):
        return "us"
    if LATAM.search(loc):
        return "latam"
    if _ANYWHERE.search(loc) or not _PLACEISH.search(_REMOTE_WORDS.sub(" ", loc)):
        return "world"
    return "other"


def country_locked(job):
    """Remote, but only for people living in a country you didn't say you're open to."""
    return remote_region(job.location or "") in ("latam", "other")


def region_of(job, profile):
    if near_home(job, profile):
        return "home"
    if near_target_city(job, profile):
        return "city"
    if job.remote:
        return "remote-" + {"us": "us", "latam": "latam", "world": "world", "other": "other"}[remote_region(job.location or "")]
    return "elsewhere"


def location_fits(job, profile, region=None):
    region = region or region_of(job, profile)
    if region in ("home", "city"):
        return profile.hybrid_ok or job.remote
    if not (job.remote and profile.remote_ok):
        return False
    if profile.remote_scope == "global":
        return True
    open_to = {"us"} | ({"latam"} if "Latin America" in (profile.open_regions or []) else set())
    return region in ("remote-us", "remote-world") or (region == "remote-latam" and "latam" in open_to)


def k(n):
    return f"${round(n / 1000)}k"


def quick_score(job, profile, phrases=None, your_tech=None):
    """Fill in role_match, location_ok, region, years_required, quick_score, quick_tier and quick_notes (no save)."""
    phrases = phrases if phrases is not None else role_phrases(profile.target_roles)
    your_tech = your_tech if your_tech is not None else {_norm_tech(s.lower()) for s in profile.skills}
    title = job.title or ""
    allow_manager = any("manager" in r.lower() for r in profile.target_roles)
    blocked = _NOT_FOR_YOU.search(title) or (_MANAGER.search(title) and not allow_manager)
    hit = phrases.search(title) if phrases else None
    if not blocked and not hit and _GOV_IT.search(title):
        hit = _GOV_IT.search(title)
    job.role_match = bool(not blocked and hit and (_ENG_TITLE.search(title) or _GOV_IT.search(title) or
                                                   hit.group(0).lower() in ("devops", "sre", "site reliability")))
    job.region = region_of(job, profile)
    job.location_ok = location_fits(job, profile, job.region)
    if not job.role_match:
        # Not one of your roles: no need to read the description.
        job.years_required, job.quick_score, job.quick_tier, job.quick_notes = None, 0, "skip", []
        return job

    notes = []  # "+ ..." helps, "- ..." hurts. Shown on the card so the ranking is never a mystery.
    yrs = profile.years_experience
    desc = job.description or ""
    job.years_required = req = years_required(desc)

    # Place
    place_pts = {"home": 18, "city": 14, "remote-us": 10, "remote-world": 10, "remote-latam": 8,
                 "remote-other": -2}.get(job.region, 0)
    label = {"home": profile.home_city, "city": near_target_city(job, profile), "remote-us": "Remote, open to the US",
             "remote-world": "Remote, anywhere", "remote-latam": "Remote, Latin America"}.get(job.region)
    if job.region == "remote-latam":
        notes.append("+ Remote in Latin America (may hire as a contractor or ask you to live there)")
    elif job.region == "remote-other":
        notes.append("- Remote, but only for residents of another country")
    elif label:
        notes.append(f"+ {label}")

    # Tools
    asked = tech_in(f"{title}\n{desc}")
    have = asked & your_tech
    overlap = len(have) / len(asked) if asked else 0.5
    if len(asked) >= 3:
        notes.append(f"{'+' if overlap >= 0.6 else '-'} You know {len(have)} of {len(asked)} tools it lists")

    # Level: title, years asked, and what the pay says about seniority
    lvl = title_level(title)
    gap = lvl - your_level(yrs)
    level_pts = {-2: 18, -1: 22, 0: 25, 1: 12}.get(gap, 0 if gap > 1 else 15)
    if gap >= 2:
        notes.append("- Title is two levels above your years")
    elif gap == 1:
        notes.append("- Senior title: a stretch, not out of reach")
    if req is None:
        years_pts = 10
    elif req <= yrs:
        years_pts = 15
        notes.append(f"+ Asks {req}+ years; you have {yrs}")
    elif req <= yrs + 2:
        years_pts = 7
        notes.append(f"- Asks {req}+ years; you have {yrs}")
    else:
        years_pts = 0
        notes.append(f"- Asks {req}+ years; you have {yrs}")

    # Pay
    pay_pts = 0
    target = profile.target_salary or 0
    floor = profile.min_salary or 0
    lo, hi = job.salary_min, job.salary_max
    if lo or hi:
        lo, hi = lo or hi, hi or lo
        if floor and hi < floor:
            pay_pts = -15
            notes.append(f"- Pays {k(lo)}–{k(hi)}, under your {k(floor)} floor")
        elif target and lo <= target * 1.25:
            pay_pts = 8
            notes.append(f"+ Pays {k(lo)}–{k(hi)}, in your range")
        else:
            # Normal for these companies: postings asking 2-5 years list a median ~$150k+ (checked Nov 2026).
            # Level is judged from the title and years asked, not the pay.
            pay_pts = 6
            notes.append(f"+ Pays {k(lo)}–{k(hi)}, above your target")

    # Job type
    salaried = not (_NOT_SALARIED.search(title) or _NOT_SALARIED.search(job.salary_text or ""))
    if not salaried:
        notes.append("- Contract, part-time or hourly")
    needs_clearance = bool(_CLEARANCE.search(title) or _CLEARANCE.search(desc[:6000])) and \
        "clearance" not in " ".join(profile.skills + [profile.notes]).lower().replace("no security clearance", "")
    if needs_clearance:
        notes.append("- Needs a security clearance")

    fresh = job.posted_at and job.posted_at >= timezone.now() - timedelta(days=14)
    score = (round(45 * overlap) + level_pts + years_pts + (place_pts if job.location_ok else 0) + (5 if fresh else 0)
             + pay_pts - (0 if salaried else 15) - (20 if needs_clearance else 0))
    job.quick_score = max(0, min(100, score))

    hard = gap >= 2 or (req is not None and req > yrs + 1) or needs_clearance or job.region == "remote-other"
    if not job.location_ok:
        tier = "skip"
    elif hard or job.quick_score < 50:
        tier = "reach"
    elif job.quick_score >= 72 and gap <= 0 and (req is None or req <= yrs) and salaried:
        tier = "safe"
    else:
        tier = "target"
    job.quick_tier = tier
    # Good news first, then the catches.
    job.quick_notes = sorted(notes, key=lambda n: n[0] != "+")
    return job
