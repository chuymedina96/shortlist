"""The free first pass. No AI, no cost: decides which of thousands of postings deserve a closer look.

It answers four questions per job:
  1. Is the title one of the roles you want?           (role_match)
  2. Can you work there? (remote in the US, or near you) (location_ok)
  3. How senior is it compared with you?               (level gap, years asked)
  4. How many of the tools it asks for do you have?    (skill overlap)
and turns that into a 0–100 score and a tier: safe, target, reach or skip.
"""
import re
from datetime import timedelta

from django.utils import timezone

# Generic words that don't tell role families apart.
_GENERIC = {"engineer", "engineering", "developer", "senior", "sr", "junior", "jr", "lead", "staff", "principal", "ii",
            "iii", "iv", "i", "the", "and", "of", "mid", "level"}
_SYNONYMS = {
    "site reliability": ["site reliability", "sre", "reliability"],
    "devops": ["devops", "dev ops", "devsecops"],
    "full stack": ["full stack", "full-stack", "fullstack"],
    "backend": ["backend", "back-end", "back end"],
    "frontend": ["frontend", "front-end", "front end"],
    "infrastructure": ["infrastructure", "infra"],
    "platform": ["platform"],
    "cloud": ["cloud"],
    "release": ["release", "build and release", "build & release"],
    "software": ["software", "swe"],
    "python": ["python", "django"],
    "ai": ["ai", "ml", "llm", "machine learning", "genai", "agents?", "agentic", "applied ai", "ai/ml"],
    "forward deployed": ["forward deployed", "forward-deployed", "deployed", "deployment", "fde"],
}
# A matched role phrase only counts when the title is an engineering job.
_ENG_TITLE = re.compile(r"\b(engineer|engineering|developer|sre|devops|programmer|architect)\b", re.I)
# Never your job, whatever else the title says.
_NOT_FOR_YOU = re.compile(
    r"\b(director|vice president|vp|head of|chief|intern|internship|recruit\w*|sales|account executive|marketing|"
    r"designer|counsel|attorney|legal|paralegal|accountant|nurse|physician|teacher|sales engineer|"
    r"customer success|support engineer|research scientist|phd|trainer|tutor|annotat\w*|rater|evaluator|"
    r"mechanical|electrical|civil|chemical|structural|hardware|firmware|manufacturing engineer|process engineer|"
    r"quality engineer|test technician|field service|freelance)\b", re.I)
_MANAGER = re.compile(r"\bmanager\b", re.I)
# Needs a security clearance you'd have to already hold.
_CLEARANCE = re.compile(r"\b(active|current)?\s*(secret|top secret|ts/sci|ts sci|ts)\b[^.\n]{0,25}\bclearance\b|"
                        r"\bclearance\b[^.\n]{0,30}\b(required|must|active)\b", re.I)
# Federal job titles don't say "engineer": IT Specialist (SYSADMIN), (APPSW), (CLOUD)... count the technical ones.
_GOV_IT = re.compile(r"\b(it|information technology) specialist\b.*\b(sysadmin|appsw|cloud|devops|infosec|netwo\w*|"
                     r"datamgt|enterprise architecture)\b", re.I)
# You want a salaried, full-time job: these get pushed down.
_NOT_SALARIED = re.compile(r"\b(contract|contractor|contract-to-hire|c2h|part[- ]time|temporary|temp|hourly|"
                           r"internship|fixed[- ]term|per hour|/ ?hr|/ ?hour|1099|w2 contract|consultant)\b", re.I)

LEVEL_WORDS = [  # checked in order, first hit wins
    (5, re.compile(r"\b(principal|distinguished|fellow)\b", re.I)),
    (4, re.compile(r"\b(staff|lead|architect)\b", re.I)),
    (3, re.compile(r"\b(senior|sr\.?|iii|level 3)\b", re.I)),
    (1, re.compile(r"\b(junior|jr\.?|associate|entry|new grad|graduate|apprentice|i)\b(?!\s*/)", re.I)),
]

TECH = ["llm", "rag", "openai", "anthropic", "langchain", "pytorch", "vector database", "aws", "gcp", "google cloud", "azure", "kubernetes", "k8s", "docker", "terraform", "ansible", "jenkins",
        "github actions", "gitlab", "circleci", "argo", "argocd", "helm", "prometheus", "grafana", "datadog", "splunk",
        "python", "golang", "go", "bash", "shell", "javascript", "typescript", "node", "react", "django", "java", "rust",
        "ruby", "rails", "postgres", "postgresql", "mysql", "redis", "kafka", "linux", "openshift", "eks", "ecs", "lambda",
        "cloudformation", "pulumi", "ci/cd", "observability", "nginx", "istio", "vault", "sql", "fastify", "rancher",
        "cloudwatch", "c++", "c#", ".net", "scala", "spark", "airflow", "snowflake", "graphql", "elasticsearch"]
_ALIASES = {"k8s": "kubernetes", "postgresql": "postgres", "golang": "go", "google cloud": "gcp", "argocd": "argo",
            "shell": "bash"}

_NON_US = re.compile(r"\b(emea|europe|uk|united kingdom|london|germany|berlin|france|paris|spain|netherlands|amsterdam|"
                     r"ireland|dublin|poland|india|bangalore|bengaluru|singapore|japan|tokyo|australia|sydney|brazil|"
                     r"mexico|canada|toronto|vancouver|ontario|apac|latam|latin america|israel|tel aviv|korea|seoul|china|"
                     r"ukraine|russia|croatia|greece|switzerland|portugal|romania|serbia|argentina|colombia|philippines|"
                     r"pakistan|nigeria|kenya|egypt|turkey|vietnam|indonesia|south africa)\b", re.I)
_STATES = ("alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|"
           "illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|"
           "mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|"
           "north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|"
           "utah|vermont|virginia|washington|west virginia|wisconsin|wyoming")
# Places that mean "you can do this job from Chicago".
_US = re.compile(r"\b(us|usa|u\.s\.a?\.?|united states|americas|north america|anywhere|worldwide|global|distributed|"
                 r"international|nyc|sf|bay area|san francisco|seattle|austin|boston|los angeles|denver|chicago|"
                 r"atlanta|miami|dc|" + _STATES + r")\b|,\s?[A-Z]{2}\b", re.I)
_PLACEISH = re.compile(r"[a-z]{3,}", re.I)
_REMOTE_WORDS = re.compile(r"\b(remote|remotely|fully|full|hybrid|only|friendly|travel|required|first|time ?zones?|"
                           r"location|work from home|wfh|based|in|or|and|the|of|ok|optional|flexible|not|listed)\b", re.I)
_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-|–|to)?\s*(?:\d{1,2})?\s*\+?\s*(?:years|yrs)\b[^.\n]{0,60}?(?:experience|exp\b)", re.I)


def _norm_tech(t):
    return _ALIASES.get(t, t)


# One pass over the text instead of one search per tool.
_TECH_RX = re.compile(r"(?<![\w])(" + "|".join(re.escape(t) for t in sorted(TECH, key=len, reverse=True) if t != "go") + r")(?![\w])")
# "go" is too common an English word; only count it in a list of languages or as golang.
_GO_RX = re.compile(r"\b(golang|go \(golang\)|in go\b|go,|go and|go or)\b")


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


_CITY_ALIASES = {
    "chicago": r"chicago|\bIL\b|illinois",
    "new york": r"new york|\bnyc\b|\bNY\b|brooklyn|manhattan",
    "los angeles": r"los angeles|\bLA\b|santa monica|culver city|playa vista|pasadena|el segundo|irvine",
    "san francisco": r"san francisco|\bSF\b|bay area|oakland|palo alto|mountain view|san jose",
}


def _city_rx(city):
    c = city.strip().lower()
    return re.compile(_CITY_ALIASES.get(c, re.escape(c)), re.I) if c else None


def near_home(job, profile):
    rx = _city_rx(profile.home_city or "")
    return bool(rx and rx.search(job.location or ""))


def near_target_city(job, profile):
    return any((rx := _city_rx(c)) and rx.search(job.location or "") for c in profile.target_cities or [])


def location_fits(job, profile):
    near = near_home(job, profile) or near_target_city(job, profile)
    if near and (profile.hybrid_ok or job.remote):
        return True
    if job.remote and profile.remote_ok:
        # "Global" takes any remote job; "US only" drops ones limited to other countries.
        return profile.remote_scope == "global" or not country_locked(job)
    return bool(near)


def country_locked(job):
    """Remote, but only for people living in some other country (e.g. 'Remote - Canada')."""
    loc = job.location or ""
    if _US.search(loc):
        return False
    # Anything left after the generic remote words is a named place outside the US: "Remote: Croatia".
    return bool(_NON_US.search(loc) or _PLACEISH.search(_REMOTE_WORDS.sub(" ", loc)))


def quick_score(job, profile, phrases=None, your_tech=None):
    """Fill in job.role_match, location_ok, years_required, quick_score and quick_tier (doesn't save)."""
    phrases = phrases if phrases is not None else role_phrases(profile.target_roles)
    your_tech = your_tech if your_tech is not None else {_norm_tech(s.lower()) for s in profile.skills}
    title = job.title or ""
    allow_manager = any("manager" in r.lower() for r in profile.target_roles)
    blocked = _NOT_FOR_YOU.search(title) or (_MANAGER.search(title) and not allow_manager)
    hit = phrases.search(title) if phrases else None
    if not blocked and not hit and _GOV_IT.search(title):
        hit = _GOV_IT.search(title)  # federal titles: "IT Specialist (SYSADMIN/CLOUD)"
    job.role_match = bool(not blocked and hit and (_ENG_TITLE.search(title) or _GOV_IT.search(title) or
                                                   hit.group(0).lower() in ("devops", "sre", "site reliability")))
    job.location_ok = location_fits(job, profile)
    if not job.role_match:
        # Not one of your roles: no need to read the description.
        job.years_required, job.quick_score, job.quick_tier = None, 0, "skip"
        return job
    job.years_required = years_required(job.description)

    asked = tech_in(f"{title}\n{job.description}")
    overlap = len(asked & your_tech) / len(asked) if asked else 0.5
    gap = title_level(title) - your_level(profile.years_experience)
    level_pts = {-2: 18, -1: 22, 0: 25, 1: 12}.get(gap, 0 if gap > 1 else 15)
    yrs = profile.years_experience
    req = job.years_required
    years_pts = 10 if req is None else 15 if req <= yrs else 7 if req <= yrs + 2 else 0
    fresh = job.posted_at and job.posted_at >= timezone.now() - timedelta(days=14)
    salary_pen = 15 if profile.min_salary and job.salary_max and job.salary_max < profile.min_salary else 0
    home = near_home(job, profile)
    other_city = not home and near_target_city(job, profile)
    # Home city first, then your other cities. Remote jobs limited to another country usually need you to live
    # there: a long shot.
    place_pts = 10 + (8 if home else 4 if other_city else 0) - (12 if job.remote and not home and country_locked(job) else 0)
    salaried = not (_NOT_SALARIED.search(title) or _NOT_SALARIED.search(job.salary_text or ""))
    salary_pen += 0 if salaried else 15
    needs_clearance = bool(_CLEARANCE.search(title) or _CLEARANCE.search((job.description or "")[:6000]))
    if needs_clearance and "clearance" not in " ".join(profile.skills + [profile.notes]).lower().replace("no security clearance", ""):
        salary_pen += 20
    else:
        needs_clearance = False

    score = round(45 * overlap) + level_pts + years_pts + (place_pts if job.location_ok else 0) + (5 if fresh else 0) - salary_pen
    job.quick_score = max(0, min(100, score))

    if not job.location_ok:
        job.quick_tier = "skip"
    elif gap >= 2 or (req is not None and req > yrs + 1) or job.quick_score < 50 or needs_clearance \
            or (job.remote and not home and not other_city and country_locked(job)):
        job.quick_tier = "reach"
    elif job.quick_score >= 72 and gap <= 0 and (req is None or req <= yrs) and salaried and not needs_clearance \
            and not (job.remote and country_locked(job)):
        job.quick_tier = "safe"
    else:
        job.quick_tier = "target"
    return job
