# Shortlist

A personal job board that only shows jobs worth applying to, sorted into **Safe**, **Target** and **Reach**.

Instead of scrolling LinkedIn, Shortlist pulls every opening from 230+ company career boards and remote job
feeds, throws out what isn't your field, level or location, and ranks the rest against your resume.
Claude (optional) reads the best matches like a blunt recruiter and writes an apply kit per job.

## Run it

```bash
# backend (http://127.0.0.1:8010)
cd backend
uv venv --python 3.13 venv && uv pip install --python venv/bin/python -r requirements.txt
cp .env.example .env            # add keys when you have them
venv/bin/python manage.py migrate
venv/bin/python manage.py setup_shortlist --resume ~/path/to/resume.docx
venv/bin/python manage.py runserver 127.0.0.1:8010

# frontend (http://localhost:5174)
cd frontend && npm install && npm run dev
```

Open http://localhost:5174, press **Refresh jobs** (about a minute), then start on **Today**.

## Where jobs come from

| Source | What it is | Key? |
|---|---|---|
| Greenhouse, Lever, Ashby, Workable | Each company's own job board, read through the public APIs those systems publish | no |
| Discovered boards | Company boards linked from postings in the feeds below. Shortlist follows them automatically | no |
| Remotive, Remote OK, Himalayas, Jobicy, Working Nomads, We Work Remotely | Worldwide remote job boards | no |
| Get on Board | Latin American tech jobs (English and Spanish); monthly USD pay converted to yearly | no |
| Hacker News "Who is hiring?" | Monthly thread, mostly startups | no |
| Adzuna | Listings collected from many US job sites, searched in Chicago, NY, LA and nationwide | free key |
| USAJOBS | Federal jobs (IT Specialist SYSADMIN/APPSW/CLOUD) | free key |
| You | Paste any LinkedIn/Indeed/referral job on the Sources page | — |

LinkedIn and Indeed don't allow tools to pull their listings (accounts get banned for it), so they come in by paste.
The remote feeds ask to be credited: every job links to its original listing and shows its source.
Feeds are pulled at most every 6 hours, as their terms ask.

## How jobs are ranked

Every job shows **why it's ranked where it is** in plain words (✓ good, ! catch): the place, how many of the tools
it lists you know, years asked versus yours, and pay against your target.

1. **Keyword pass (free, every job).** Title must be one of your target roles. Location must work: your home city
   (ranked first), your other cities, or remote. It then scores tool overlap, title level against your years,
   years asked, freshness and pay. Contract/part-time, clearance-required, below-your-pay-floor and
   remote-but-only-for-residents-of-another-country jobs get pushed down.
2. **Claude pass (needs `ANTHROPIC_API_KEY`).** After each refresh Claude reads your top 40 unread matches and gives
   an honest interview-chance score, tier, why it fits, gaps and red flags. Uses Haiku 5.5 (cheap) by default.
3. **Apply kit (one click per job).** Tailored summary and bullets, short cover letter, a LinkedIn note to the
   hiring manager, screening answers, interview prep and "don't overclaim" notes. Uses Opus 5.5. Built only from
   what's on your resume.

Shortlist never submits applications for you. Auto-apply tools get accounts flagged and send weak, generic
applications; five strong ones a day beat fifty sprayed ones.
