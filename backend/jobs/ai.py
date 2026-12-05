"""Claude reads jobs for you.

score_job:  "Should I apply, and how likely is it to go anywhere?" -> score, tier, reasons, gaps, red flags.
build_kit:  "Help me apply well" -> tailored summary and bullets, a short cover letter, a note to send a
            hiring manager or recruiter, answers to likely screening questions, and what to prep.

Both only reframe what's already on your resume. Inventing experience gets people caught in interviews.
"""
import json

import anthropic
from django.conf import settings


class AIUnavailable(Exception):
    pass


def enabled():
    return bool(settings.ANTHROPIC_API_KEY)


_client = None


def client():
    global _client
    if not enabled():
        raise AIUnavailable("Add ANTHROPIC_API_KEY to backend/.env to turn on AI scoring.")
    if _client is None:
        _client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, max_retries=3)
    return _client


def _profile_block(p):
    return (
        f"CANDIDATE: {p.name or 'the candidate'} — {p.headline}\n"
        f"Home: {p.home_city} (first choice). Would also work in: {', '.join(p.target_cities) or 'nowhere else'}. "
        f"Remote OK: {p.remote_ok} "
        f"({'anywhere in the world' if p.remote_scope == 'global' else 'US only'}). Hybrid near home OK: {p.hybrid_ok}. "
        f"Salary floor: {'$' + format(p.min_salary, ',') if p.min_salary else 'none given'}. "
        f"Aiming for: {'$' + format(p.target_salary, ',') if p.target_salary else 'not given'}. "
        f"Open to remote roles in: {', '.join(['United States'] + (p.open_regions or []))}"
        f"{' and worldwide' if p.remote_scope == 'global' else ''}.\n"
        f"Years of relevant experience: {p.years_experience}.\n"
        f"Target roles: {', '.join(p.target_roles) or 'not set'}.\n"
        f"Skills: {', '.join(p.skills) or 'see resume'}.\n"
        f"Candidate's own notes: {p.notes or 'none'}\n\n"
        f"RESUME:\n{p.resume_text or '(no resume pasted yet)'}"
    )


def _system(p, role):
    # The profile is identical on every call, so it's cached and later calls read it for a fraction of the price.
    return [
        {"type": "text", "text": role},
        {"type": "text", "text": _profile_block(p), "cache_control": {"type": "ephemeral"}},
    ]


def _posting(job, limit=14000):
    desc = job.description or "(no description; judge from the title and company)"
    if len(desc) > limit:
        desc = desc[:limit] + "\n…(cut for length)"
    return (f"JOB POSTING\nCompany: {job.company}\nTitle: {job.title}\nLocation: {job.location or 'not listed'}"
            f"{' (remote)' if job.remote else ''}\nPay: {job.salary_text or 'not listed'}\n"
            f"Source: {job.source.name}\n\n{desc}")


def _json(resp):
    if resp.stop_reason == "refusal":
        raise AIUnavailable("Claude declined to read this posting.")
    if resp.stop_reason == "max_tokens":
        raise AIUnavailable("Claude's answer was cut off; try again.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    return json.loads(text)


def _obj(props, required=None):
    return {"type": "object", "properties": props, "required": required or list(props), "additionalProperties": False}


_STR_LIST = {"type": "array", "items": {"type": "string"}}

SCORE_SCHEMA = _obj({
    "fit_score": {"type": "integer", "description": "0-100: chance this candidate gets a first interview."},
    "tier": {"type": "string", "enum": ["safe", "target", "reach", "skip"]},
    "summary": {"type": "string", "description": "One or two plain sentences: what the job is and the honest verdict."},
    "reasons": {**_STR_LIST, "description": "Up to 4 concrete reasons it fits, citing the candidate's real experience."},
    "gaps": {**_STR_LIST, "description": "Must-haves or strong asks the candidate lacks or can't show."},
    "red_flags": {**_STR_LIST, "description": "Clearance, relocation, real level mismatch, pay below floor, vague or spammy post, etc."},
    "keywords": {**_STR_LIST, "description": "Up to 8 terms from the posting the resume should use, only ones the candidate can back up."},
})

SCORE_ROLE = """You are a blunt, experienced tech recruiter helping one candidate decide where to spend limited applications.
Judge the posting against the candidate below. Be honest, not encouraging: a wasted application costs them hours.

Tiers:
- safe: they meet nearly every must-have, the level is at or below theirs. A strong, likely interview.
- target: they meet most must-haves; one or two stretches they can explain. Realistic.
- reach: a level up, or missing a must-have, but the upside is worth one well-aimed shot.
- skip: wrong field, needs a clearance or location they don't have, below their pay floor, or the post looks unreal.

fit_score is your honest estimate of the chance of a first interview from a good application (0-100).
Location: jobs in or near their home city come first. They're open to remote work anywhere in the world, but a
remote job limited to residents of another country usually needs local work authorization or an employer of
record: flag that under red_flags and lower the score unless the post says contractors or any country are welcome.
They want a salaried, full-time job in their field (DevOps, cloud, platform, backend, full stack, software
engineering). Contract, part-time and hourly roles are a red flag. If the posting lists pay, judge it against their
floor and what someone at their level can realistically negotiate.
Weigh how recent their experience is: gaps and non-tech jobs since their last engineering role are real, but
self-built production products (shipped apps, payments, deployed backends) count as engineering experience.
Cite specifics from the resume, never generic praise. Never claim they have something the resume doesn't show."""


def score_job(profile, job):
    resp = client().messages.create(
        model=settings.SCORING_MODEL,
        max_tokens=1500,
        system=_system(profile, SCORE_ROLE),
        messages=[{"role": "user", "content": _posting(job)}],
        output_config={"format": {"type": "json_schema", "schema": SCORE_SCHEMA}},
    )
    out = _json(resp)
    out["fit_score"] = max(0, min(100, int(out.get("fit_score", 0))))
    return out


KIT_SCHEMA = _obj({
    "verdict": {"type": "string", "description": "Two sentences: should they apply, and the angle that gets them noticed."},
    "resume_summary": {"type": "string", "description": "A 2-3 sentence resume summary aimed at this job."},
    "resume_bullets": {"type": "array", "items": _obj({
        "bullet": {"type": "string"},
        "from": {"type": "string", "description": "Which real resume line or project this is reworded from."},
    }), "description": "4-6 bullets rewritten from their real experience to match this posting."},
    "cover_letter": {"type": "string", "description": "Under 220 words. Specific to this company. No clichés, no 'I am writing to express'."},
    "outreach": _obj({
        "who": {"type": "string", "description": "Which person to find (e.g. 'the Platform team's engineering manager') and how to find them on LinkedIn."},
        "message": {"type": "string", "description": "A LinkedIn note under 300 characters."},
    }),
    "screening_answers": {"type": "array", "items": _obj({"question": {"type": "string"}, "answer": {"type": "string"}}),
                          "description": "3-4 questions this application form or recruiter screen will likely ask, with answers."},
    "interview_prep": {**_STR_LIST, "description": "4-6 things to brush up on or stories to have ready."},
    "careful": {**_STR_LIST, "description": "Places where claiming more would be stretching the truth, and how to talk about them honestly."},
})

KIT_ROLE = """You help one candidate apply to one job and stand out. You write like a sharp engineer, not a marketer:
short sentences, concrete numbers from their resume, no buzzword soup.

Hard rules:
- Use only experience, numbers and tools that appear in the resume or notes. Reword and reorder; never invent.
- If the posting asks for something they lack, don't paper over it. Put it under "careful" with an honest framing.
- The cover letter and outreach note must mention something specific to this company or team from the posting.
- Address gaps since their last engineering job directly but briefly, using their own projects if the resume has them."""


def build_kit(profile, job, match=None):
    resp = client().messages.create(
        model=settings.KIT_MODEL,
        max_tokens=16000,
        system=_system(profile, KIT_ROLE),
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": _posting(job, limit=20000) +
                   (f"\n\nWHAT CLAUDE ALREADY NOTED ABOUT THIS JOB\nFit: {match.ai_summary}\nGaps: {'; '.join(match.ai_gaps)}"
                    if match and match.ai_summary else "")}],
        output_config={"format": {"type": "json_schema", "schema": KIT_SCHEMA}},
    )
    return _json(resp)


PROFILE_SCHEMA = _obj({
    "headline": {"type": "string", "description": "Their current or most recent job title, as a short headline."},
    "kind": {"type": "string", "enum": ["tech", "general"],
             "description": "tech = software, IT, DevOps, data or cloud work; general = any other field."},
    "target_roles": {**_STR_LIST, "description": "3-5 job titles to search for next: what they do now and natural next steps, "
                                                  "as titles employers actually post. No levels above their experience."},
    "suggested_roles": {**_STR_LIST, "description": "Up to 6 more related titles worth trying, including adjacent fields."},
    "skills": {**_STR_LIST, "description": "Up to 25 concrete skills, tools, licenses and certifications shown on the resume."},
    "years_experience": {"type": "integer", "description": "Years of paid work relevant to the target roles."},
    "home_city": {"type": "string", "description": "City they live in, if the resume says; otherwise empty."},
})

PROFILE_ROLE = """You read one person's resume and set up their job search. Be practical: suggest job titles that
real employers post and that this person could get hired for now, plus a few one step up. Only list skills the
resume actually shows. Never invent experience."""


def extract_profile(resume_text):
    resp = client().messages.create(
        model=settings.SCORING_MODEL,
        max_tokens=2000,
        system=PROFILE_ROLE,
        messages=[{"role": "user", "content": f"RESUME:\n{resume_text[:20000]}"}],
        output_config={"format": {"type": "json_schema", "schema": PROFILE_SCHEMA}},
    )
    return _json(resp)
