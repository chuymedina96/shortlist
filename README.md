# Shortlist

I got tired of scrolling LinkedIn for hours and applying to jobs that were never a fit, so I built my own job board.
Shortlist pulls openings straight from company career sites (around 700 sources), throws out anything that isn't my
field, level or location, and ranks what's left against my resume as **Safe**, **Target** or **Reach**. Each job
card says *why* it landed where it did, so I'm not trusting a black box.

It runs locally. I use it every day for my own search, and it also handles a few other people (family members), each
with their own resume, targets and matches.

**Stack:** Django 5 + Django REST Framework, SQLite, React 19 + Vite, the Anthropic API (optional).

## What it does

- **Refresh** pulls every enabled source in parallel (about a minute), saves new postings, and scores all of them.
- **Today** shows the handful of jobs worth applying to right now, best first.
- **Job panel** shows a plain-language brief of the posting (pay, requirements, schedule flags like shifts or
  travel), the match reasons, and buttons to score it with Claude or build an apply kit.
- **All matches** is the full ranked board with filters.
- **My applications** tracks what went out, when, and what came back (by stage, or as weekly and daily counts with
  a streak), plus follow-up reminders.
- **People** lets one install run searches for several people. Jobs are shared; matches are per person.
- **Job sources** lets you turn feeds on and off, or paste a LinkedIn/Indeed job by hand.

## How the code is laid out

```
backend/
  config/            Django settings (loads keys from backend/.env)
  jobs/
    sources.py       One fetcher per job board API; every feed is normalized into the same job shape
    refresh.py       The refresh run: thread pool over sources, save, rescore, then the optional AI pass
    matching.py      The free scoring pass (no AI): title, location, seniority, tools, pay -> 0–100 + tier + reasons
    brief.py         Splits a raw posting at its own headings and pulls out pay and scheduling flags
    ai.py            Claude calls: honest fit score, and the apply kit (structured JSON output)
    profiles.py      Reads a PDF/DOCX resume and drafts a search profile (pattern matching, or Claude if a key is set)
    tracking.py      Application stats: weeks run Monday–Sunday in Chicago time, daily counts, streaks
    applications.py  Links a job to the resume/cover letter I actually sent for it
    models.py        Person, Profile, Source, Job, Match, RefreshRun
    views.py         The REST API (people, jobs, today, pipeline, sources, refresh)
    tests.py         33 tests
frontend/src/
  App.jsx            Routing and layout
  pages.jsx          Today, All matches, the stage pipeline
  JobPanel.jsx       The job detail side panel
  applications.jsx   Application tracker and charts
  people.jsx         Adding people and uploading their resumes
  settings.jsx       Profile and source settings
  api.js             Small fetch wrapper for the Django API
```

### Where jobs come from

Only feeds that are meant to be read by programs. Most companies post jobs through an applicant tracking system
(Greenhouse, Lever, Ashby, Workable, Workday, SmartRecruiters, Rippling, Breezy, Gem) and those systems publish
public job board APIs. On top of that: remote job boards (Remotive, Remote OK, Himalayas, Jobicy, Working Nomads,
We Work Remotely), Latin American boards (Get on Board), Hacker News "Who is hiring?", Adzuna, and USAJOBS.

When a posting from a feed links to a company board that isn't tracked yet, Shortlist adds that board as a new
source, which is how it grew from about 230 sources to about 700.

LinkedIn and Indeed don't allow automated access, so jobs from there come in by pasting the link and description.
Feeds are pulled at most every 6 hours, and every job links back to its original listing.

### How ranking works

1. **Free pass, every job.** `matching.py` checks whether the title is one of your target roles (English or
   Spanish), whether you can work it (home city, other cities you'd move to, or remote in a region you're open to),
   seniority against your years, how many of the listed tools you know, and pay against your floor. Contract,
   clearance-required, and remote-but-only-for-another-country jobs get pushed down. The output is a 0–100 score,
   a tier and the list of reasons shown on the card.
2. **Claude pass (optional).** After a refresh, Claude Haiku reads the top 40 unread matches and gives an
   interview-chance score with gaps and red flags.
3. **Apply kit (one click).** Claude Opus writes a tailored summary and bullets, a short cover letter, a note to the
   hiring manager, screening answers and interview prep, using only what's already on the resume. Making up
   experience gets you caught in interviews, so the prompt forbids it.

Shortlist never submits applications. Auto-apply tools get accounts flagged and send generic applications.

## Run it

```bash
# backend: http://127.0.0.1:8010
cd backend
python3 -m venv venv && venv/bin/pip install -r requirements.txt
cp .env.example .env                 # every key is optional
venv/bin/python manage.py migrate
venv/bin/python manage.py setup_shortlist --resume ~/path/to/resume.docx
venv/bin/python manage.py runserver 127.0.0.1:8010

# frontend: http://localhost:5174
cd frontend && npm install && npm run dev
```

Open http://localhost:5174, press **Refresh jobs**, then start on **Today**.

Tests: `cd backend && venv/bin/python manage.py test jobs`

## How I built it

I built this with Claude Code as a pair programmer: I decide what the app should do, review every change, run it
against my real job search, and push back when something's wrong. That's why some commits carry a
`Co-Authored-By: Claude` line. It's how I work now, and I think being upfront about it beats hiding it.

Your resume, database, generated applications and API keys stay on your machine and are git-ignored.
