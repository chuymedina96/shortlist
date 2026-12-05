"""First-time setup: add the starter boards and (optionally) load your resume.

    python manage.py setup_shortlist --resume ~/Downloads/My_Resume.docx

Every board below answered on its public API when this list was made (Nov 2026).
Add more from the Sources page by pasting any Greenhouse, Lever or Ashby board link.
"""
import subprocess
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from jobs.models import Person, Profile, Source

BOARDS = {
    "greenhouse": {
        "stripe": "Stripe", "figma": "Figma", "discord": "Discord", "cloudflare": "Cloudflare", "datadog": "Datadog",
        "gitlab": "GitLab", "mongodb": "MongoDB", "robinhood": "Robinhood", "coinbase": "Coinbase",
        "instacart": "Instacart", "reddit": "Reddit", "dropbox": "Dropbox", "pinterest": "Pinterest", "lyft": "Lyft",
        "airbnb": "Airbnb", "anthropic": "Anthropic", "vercel": "Vercel", "databricks": "Databricks",
        "elastic": "Elastic", "grafanalabs": "Grafana Labs", "twilio": "Twilio", "okta": "Okta", "samsara": "Samsara",
        "asana": "Asana", "duolingo": "Duolingo", "affirm": "Affirm", "chime": "Chime", "brex": "Brex",
        "gusto": "Gusto", "flexport": "Flexport", "fivetran": "Fivetran", "pagerduty": "PagerDuty",
        "newrelic": "New Relic", "circleci": "CircleCI", "netlify": "Netlify", "planetscale": "PlanetScale",
        "cockroachlabs": "Cockroach Labs", "tailscale": "Tailscale", "gofundme": "GoFundMe",
        # Chicago
        "sproutsocial": "Sprout Social", "groupon": "Groupon", "project44": "project44", "enova": "Enova",
        "jellyvision": "Jellyvision", "cameo": "Cameo", "relativity": "Relativity", "spothero": "SpotHero",
        # AI, infra and remote-first companies most job boards don't surface well
        "scaleai": "Scale AI", "gleanwork": "Glean", "togetherai": "Together AI", "canonical": "Canonical",
        "wikimedia": "Wikimedia", "mozilla": "Mozilla", "chainguard": "Chainguard", "abnormalsecurity": "Abnormal Security",
        "zscaler": "Zscaler", "fastly": "Fastly", "nebius": "Nebius", "coreweave": "CoreWeave",
        # More Chicago, New York, LA and remote-first employers
        "airtable": "Airtable", "akunacapital": "Akuna Capital", "attentive": "Attentive", "betterment": "Betterment", "bitwarden": "Bitwarden", "block": "Block", "boulevard": "Boulevard", "braze": "Braze", "builtin": "Built In", "calm": "Calm", "clear": "CLEAR", "cleo": "Cleo", "coursera": "Coursera", "cultureamp": "Culture Amp", "current": "Current", "doordashusa": "DoorDash", "drweng": "DRW", "epicgames": "Epic Games", "flatironhealth": "Flatiron Health", "greenhouse": "Greenhouse", "honeycomb": "Honeycomb", "imc": "IMC Trading", "jfrog": "JFrog", "jumptrading": "Jump Trading", "justworks": "Justworks", "khanacademy": "Khan Academy", "lattice": "Lattice", "launchdarkly": "LaunchDarkly", "mercury": "Mercury", "nextdoor": "Nextdoor", "oscar": "Oscar Health", "peloton": "Peloton", "remote": "Remote.com", "riotgames": "Riot Games", "roblox": "Roblox", "scopely": "Scopely", "seatgeek": "SeatGeek", "singlestore": "SingleStore", "spacex": "SpaceX", "squarespace": "Squarespace", "sumologic": "Sumo Logic", "talkspace": "Talkspace", "taskrabbit": "TaskRabbit", "thenewyorktimes": "The New York Times", "toast": "Toast", "twitch": "Twitch", "udemy": "Udemy", "yext": "Yext", "ziprecruiter": "ZipRecruiter", "zocdoc": "Zocdoc",
    },
    "lever": {"palantir": "Palantir", "spotify": "Spotify", "outreach": "Outreach", "shieldai": "Shield AI",
              "zoox": "Zoox",
        # More Chicago, New York, LA and remote-first employers
        "gopuff": "Gopuff", "lyrahealth": "Lyra Health", "olo": "Olo", "ro": "Ro", "sonatype": "Sonatype", "tala": "Tala", "toptal": "Toptal",},
    "ashby": {
        "openai": "OpenAI", "ramp": "Ramp", "linear": "Linear", "notion": "Notion", "supabase": "Supabase",
        "replit": "Replit", "posthog": "PostHog", "vanta": "Vanta", "cursor": "Cursor", "modal": "Modal",
        "render": "Render", "railway": "Railway", "neon": "Neon",
        "cohere": "Cohere", "perplexity": "Perplexity", "harvey": "Harvey", "sierra": "Sierra", "decagon": "Decagon",
        "langchain": "LangChain", "baseten": "Baseten", "elevenlabs": "ElevenLabs", "writer": "Writer",
        "cognition": "Cognition", "lovable": "Lovable", "claylabs": "Clay", "mercor": "Mercor", "zapier": "Zapier",
        "duck-duck-go": "DuckDuckGo", "temporal": "Temporal", "coder": "Coder", "kraken.com": "Kraken",
        "airbyte": "Airbyte", "doppler": "Doppler", "pinecone": "Pinecone", "vapi": "Vapi", "n8n": "n8n",
        "anyscale": "Anyscale", "e2b": "E2B", "browserbase": "Browserbase",
        # More Chicago, New York, LA and remote-first employers
        "1password": "1Password", "angi": "Angi", "arrive": "Arrive (ParkWhiz)", "buffer": "Buffer", "clickhouse": "ClickHouse", "close": "Close", "ghost": "Ghost", "goodrx": "GoodRx", "headway": "Headway", "hightouch": "Hightouch", "paxos": "Paxos", "plaid": "Plaid", "redis": "Redis", "sentry": "Sentry", "snowflake": "Snowflake", "snyk": "Snyk", "spoton": "SpotOn", "thumbtack": "Thumbtack", "vultr": "Vultr", "webflow": "Webflow",
    },
    # Whole-market feeds, worldwide remote
    "remotive": {"software-dev": "Remotive · Software", "devops": "Remotive · DevOps"},
    "hn": {"whoishiring": "Hacker News · Who's Hiring"},
    "remoteok": {"devops": "Remote OK · DevOps", "backend": "Remote OK · Backend", "full-stack": "Remote OK · Full Stack",
                 "cloud": "Remote OK · Cloud", "sys-admin": "Remote OK · Sysadmin"},
    "himalayas": {"devops": "Himalayas · DevOps", "site reliability": "Himalayas · SRE",
                  "platform engineer": "Himalayas · Platform", "cloud engineer": "Himalayas · Cloud",
                  "full stack": "Himalayas · Full Stack", "backend engineer": "Himalayas · Backend",
                  "software engineer": "Himalayas · Software Engineer"},
    "jobicy": {"devops": "Jobicy · DevOps", "python": "Jobicy · Python", "full-stack": "Jobicy · Full Stack",
               "kubernetes": "Jobicy · Kubernetes", "sre": "Jobicy · SRE", "cloud": "Jobicy · Cloud", "aws": "Jobicy · AWS"},
    "getonbrd": {"programming": "Get on Board · Programming (LATAM)", "sysadmin-devops-qa": "Get on Board · DevOps (LATAM)"},
    "workingnomads": {"Development": "Working Nomads · Development"},
    "weworkremotely": {"remote-devops-sysadmin-jobs": "We Work Remotely · DevOps",
                       "remote-back-end-programming-jobs": "We Work Remotely · Backend",
                       "remote-full-stack-programming-jobs": "We Work Remotely · Full Stack"},
    # Need your own free keys in backend/.env; skipped until then.
    "adzuna": {f"{what}|{where}": f"Adzuna · {what.title()} · {where or 'US / remote'}"
               for what in ("devops engineer", "site reliability engineer", "cloud engineer", "platform engineer",
                            "full stack engineer", "backend engineer", "python developer")
               for where in ("Chicago", "New York", "Los Angeles", "")},
    "usajobs": {k: f"USAJOBS · {k.title()}" for k in ("devops", "cloud engineer", "site reliability", "IT specialist sysadmin",
                                                      "IT specialist application software")},
}

# Remote jobs outside engineering that still use your skills (support, implementation, IT, QA, ops, data,
# writing, bilingual). Shown on their own "Adjacent" track so they never crowd the tech list.
ADJACENT_BOARDS = {
    "remotive": {"customer-support": "Remotive · Customer Support", "qa": "Remotive · QA",
                 "data": "Remotive · Data", "project-management": "Remotive · Project Mgmt",
                 "writing": "Remotive · Writing", "all-others": "Remotive · Other"},
    "remoteok": {"support": "Remote OK · Support", "customer-support": "Remote OK · Customer Support",
                 "qa": "Remote OK · QA", "analyst": "Remote OK · Analyst", "operations": "Remote OK · Operations"},
    "himalayas": {q: f"Himalayas · {q.title()}" for q in (
        "technical support", "customer success", "implementation", "solutions engineer", "technical account manager",
        "it support", "systems administrator", "qa analyst", "data analyst", "operations analyst",
        "technical writer", "integration specialist", "bilingual spanish", "onboarding specialist",
        "project coordinator", "linux administrator", "it operations", "noc", "content operations",
        "content manager", "release manager", "help desk")},
    "jobicy": {"support": "Jobicy · Support", "customer-success": "Jobicy · Customer Success",
               "qa": "Jobicy · QA", "data-analysis": "Jobicy · Data", "technical-writing": "Jobicy · Writing"},
    "workingnomads": {"Customer Success": "Working Nomads · Customer Success",
                      "System Administration": "Working Nomads · Sysadmin", "Management": "Working Nomads · Mgmt"},
    "weworkremotely": {"remote-customer-support-jobs": "We Work Remotely · Customer Support",
                       "remote-management-and-finance-jobs": "We Work Remotely · Mgmt & Ops"},
    "adzuna": {f"{what}|": f"Adzuna · {what.title()} · US / remote" for what in (
        "technical support remote", "customer success remote", "implementation specialist remote",
        "it support remote", "solutions engineer remote", "technical account manager remote",
        "bilingual spanish remote", "qa analyst remote", "data analyst remote", "systems administrator remote",
        "technical writer remote", "integration specialist remote", "operations analyst remote",
        "system administrator remote", "linux administrator remote", "it administrator remote",
        "noc technician remote", "it operations remote", "application support analyst remote",
        "production support remote", "cloud support remote", "content manager remote",
        "content operations remote", "release manager remote", "cms administrator remote",
        "digital content specialist remote", "web content manager remote", "release coordinator remote",
        "help desk remote", "desktop support remote", "m365 administrator remote")},
}

DEFAULT_ROLES = ["DevOps Engineer", "Site Reliability Engineer", "Platform Engineer", "Cloud Engineer",
                 "Infrastructure Engineer", "Release Engineer", "Backend Engineer", "Full Stack Engineer",
                 "Software Engineer", "Python Developer"]
# Roles taken off the default list: still findable by search, just not chased.
RETIRED_ROLES = {"Forward Deployed Engineer", "AI Engineer", "Applied AI Engineer", "ML Platform Engineer"}
RETIRED_FEEDS = [("remoteok", "ai"), ("himalayas", "forward deployed"), ("himalayas", "ai engineer"), ("jobicy", "llm"),
                 ("jobicy", "ai")]


def read_resume(path):
    p = Path(path).expanduser()
    if not p.exists():
        raise CommandError(f"No file at {p}")
    if p.suffix.lower() in (".docx", ".doc", ".rtf", ".pages"):
        return subprocess.run(["textutil", "-convert", "txt", "-stdout", str(p)], capture_output=True, text=True,
                              check=True).stdout
    if p.suffix.lower() == ".pdf":
        raise CommandError("PDFs: open it, copy all the text and paste it on the Profile page instead.")
    return p.read_text()


class Command(BaseCommand):
    help = "Add the starter job boards and load your resume into your profile."

    def add_arguments(self, parser):
        parser.add_argument("--resume", help="Path to a .docx or .txt resume")

    def handle(self, *args, resume=None, **opts):
        added = 0
        for kind, boards in [*BOARDS.items(), *ADJACENT_BOARDS.items()]:
            for slug, name in boards.items():
                _, made = Source.objects.get_or_create(kind=kind, slug=slug, defaults={"name": name})
                added += made
        self.stdout.write(f"Boards: {added} added, {Source.objects.exclude(kind='manual').count()} total.")

        owner = Person.objects.filter(is_owner=True).first() or Person.objects.create(name="Me", is_owner=True)
        p = Profile.for_person(owner)
        for kind, slug in RETIRED_FEEDS:
            Source.objects.filter(kind=kind, slug=slug).delete()
        p.target_roles = [r for r in dict.fromkeys(p.target_roles + DEFAULT_ROLES) if r not in RETIRED_ROLES]
        if not p.target_cities:
            p.target_cities = ["Chicago", "New York", "Los Angeles"]
        if not p.target_salary:
            p.min_salary, p.target_salary = 60_000, 80_000
        if not p.open_regions:
            p.open_regions = ["Latin America"]
        if resume:
            p.resume_text = read_resume(resume).strip()
            self.stdout.write(f"Resume loaded ({len(p.resume_text):,} characters).")
        p.save()
        self.stdout.write(self.style.SUCCESS("Ready. Start the server and press Refresh."))
