"""Refresh = pull every enabled board, score everything for free, then have Claude read the best few."""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from . import ai
from .matching import quick_score, role_phrases, _norm_tech
from types import SimpleNamespace

from .models import Job, Match, Person, Profile, RefreshRun, Source
from .sources import ATS, FEEDS, FETCHERS, SLOW_ATS, MissingKey, board_links

log = logging.getLogger(__name__)
# Remotive asks for no more than 4 pulls a day; HN's thread only changes monthly.
# Public feeds ask for a few pulls a day at most (Remotive: max 4). Company boards are fine every refresh.
MIN_GAP = {k: timedelta(hours=6) for k in FEEDS | SLOW_ATS}
_lock = threading.Lock()


def _set(run, **kw):
    for k, v in kw.items():
        setattr(run, k, v)
    run.save(update_fields=list(kw))


def _fetch(src):
    try:
        return src, list(FETCHERS[src.kind](src.slug, src.name)), None
    except MissingKey as e:
        return src, None, f"Needs a key: {e}"
    except Exception as e:  # one broken board shouldn't stop the rest
        return src, None, f"{type(e).__name__}: {e}"[:300]


UPSERT_FIELDS = ["company", "title", "location", "remote", "url", "description", "salary_text", "salary_min",
                 "salary_max", "posted_at", "last_seen_at", "is_open"]


def save_jobs(src, rows, now):
    existing = {j.external_id: j for j in Job.objects.filter(source=src)}
    new, changed, seen = [], [], set()
    for r in rows:
        if not r.get("url") or not r.get("title") or r["external_id"] in seen:
            continue
        seen.add(r["external_id"])
        r = {**r, "company": (r["company"] or src.name)[:160], "title": r["title"][:300],
             "location": (r["location"] or "")[:300], "url": r["url"][:600], "salary_text": (r["salary_text"] or "")[:200]}
        job = existing.get(r["external_id"])
        if job:
            for k in UPSERT_FIELDS:
                setattr(job, k, r.get(k, getattr(job, k)))
            job.last_seen_at, job.is_open = now, True
            changed.append(job)
        else:
            new.append(Job(source=src, first_seen_at=now, last_seen_at=now, **r))
    Job.objects.bulk_create(new, batch_size=500)
    Job.objects.bulk_update(changed, UPSERT_FIELDS, batch_size=500)
    # Gone from the board = filled or pulled.
    Job.objects.filter(source=src, is_open=True).exclude(external_id__in=seen).update(is_open=False)
    return len(new)


SCORE_FIELDS = ["role_match", "location_ok", "region", "track", "years_required", "quick_score", "quick_tier", "quick_notes"]
POSTING_FIELDS = ["title", "location", "remote", "description", "posted_at", "salary_min", "salary_max", "salary_text"]


def people_to_score():
    """Everyone with a profile worth searching for."""
    return [p for p in Person.objects.select_related("profile") if hasattr(p, "profile") and p.profile.ready]


def rescore_person(person, profile=None):
    """Free keyword score of every open job for one person. Keeps a Match only for jobs that fit their roles
    (or that they've already acted on). Only rows whose score actually changed are written back."""
    profile = profile or Profile.for_person(person)
    phrases = role_phrases(profile.target_roles, profile.kind)
    yours = {_norm_tech(s.lower()) for s in profile.skills}
    existing = {m.job_id: m for m in Match.objects.filter(person=person).only("id", "job_id", *SCORE_FIELDS)}
    new, changed = [], []
    for job in Job.objects.filter(is_open=True).only("id", *POSTING_FIELDS).iterator(chunk_size=2000):
        m = existing.get(job.id)
        if m and m.track == "agency":  # hand-curated agency outreach: never re-scored
            continue
        t = SimpleNamespace(**{f: getattr(job, f) for f in POSTING_FIELDS})
        quick_score(t, profile, phrases, yours)
        if m:
            if tuple(getattr(m, f) for f in SCORE_FIELDS) != tuple(getattr(t, f) for f in SCORE_FIELDS):
                for f in SCORE_FIELDS:
                    setattr(m, f, getattr(t, f))
                changed.append(m)
        elif t.role_match:
            new.append(Match(person=person, job_id=job.id, **{f: getattr(t, f) for f in SCORE_FIELDS}))
    Match.objects.bulk_create(new, batch_size=1000)
    Match.objects.bulk_update(changed, SCORE_FIELDS, batch_size=500)
    return len(new) + len(changed)


def rescore_all():
    """Re-score every open job for everyone. Runs after each refresh."""
    return sum(rescore_person(p, p.profile) for p in people_to_score())


def apply_score(match, out):
    match.ai_score, match.ai_tier = out["fit_score"], out["tier"]
    match.ai_summary, match.ai_reasons, match.ai_gaps = out["summary"], out["reasons"], out["gaps"]
    match.ai_red_flags, match.ai_keywords, match.ai_scored_at = out["red_flags"], out["keywords"], timezone.now()
    match.save(update_fields=["ai_score", "ai_tier", "ai_summary", "ai_reasons", "ai_gaps", "ai_red_flags",
                              "ai_keywords", "ai_scored_at"])


def ai_candidates(person, limit):
    """Their best keyword matches Claude hasn't read yet (or read before they changed their profile)."""
    profile = Profile.for_person(person)
    qs = Match.objects.filter(person=person, job__is_open=True, role_match=True, location_ok=True) \
        .exclude(status="hidden").exclude(quick_tier="skip").select_related("job", "job__source")
    stale = qs.filter(ai_scored_at__isnull=True) | qs.filter(ai_scored_at__lt=profile.updated_at)
    return profile, list(stale.order_by("-quick_score", "-job__posted_at")[:limit])


def discover_boards(limit):
    """Postings from feeds and HN often link to the company's own job board. Follow those boards from now on:
    every company found this way brings all its other openings, including ones no feed carries."""
    known = set(Source.objects.values_list("kind", "slug"))
    found = {}
    for desc, url in Job.objects.filter(is_open=True).exclude(source__kind__in=ATS).values_list("description", "url"):
        for kind, slug in board_links(f"{url} {desc}"):
            if (kind, slug.lower()) not in known and (kind, slug) not in known:
                found[(kind, slug)] = found.get((kind, slug), 0) + 1
    added = []
    for (kind, slug), _ in sorted(found.items(), key=lambda x: -x[1])[:limit]:
        try:
            rows = list(FETCHERS[kind](slug, slug))
        except Exception:
            continue
        if not rows:
            continue
        name = rows[0]["company"] if rows[0]["company"] and rows[0]["company"] != slug else slug.replace("-", " ").title()
        src = Source.objects.create(kind=kind, slug=slug, name=name[:120], discovered=True)
        save_jobs(src, rows, timezone.now())
        src.last_fetched_at, src.last_count = timezone.now(), len(rows)
        src.save(update_fields=["last_fetched_at", "last_count"])
        added.append(src.name)
    return added


def ai_score_batch(limit, on_progress=None, person=None):
    """Have Claude read the best unread matches. The limit is shared across everyone being scored."""
    if not ai.enabled() or limit <= 0:
        return 0, []
    people = [person] if person else people_to_score()
    work = []
    for p in people:
        profile, matches = ai_candidates(p, max(1, limit // max(1, len(people))))
        work += [(profile, m) for m in matches]
    done, errors = 0, []
    with ThreadPoolExecutor(4) as ex:
        futs = {ex.submit(ai.score_job, profile, m.job): m for profile, m in work}
        for f in as_completed(futs):
            m = futs[f]
            try:
                apply_score(m, f.result())
                done += 1
            except Exception as e:
                errors.append(f"{m.job.company}: {type(e).__name__}: {e}"[:200])
            if on_progress:
                on_progress(done, len(work))
    return done, errors


def run_refresh(run_id, sources=None):
    close_old_connections()
    run = RefreshRun.objects.get(pk=run_id)
    try:
        now = timezone.now()
        srcs = [s for s in (sources or Source.objects.filter(enabled=True).exclude(kind="manual"))
                if not (s.kind in MIN_GAP and s.last_fetched_at and now - s.last_fetched_at < MIN_GAP[s.kind])]
        _set(run, stage="fetching", detail=f"Reading {len(srcs)} boards…")
        done = 0
        with ThreadPoolExecutor(8) as ex:
            for f in as_completed([ex.submit(_fetch, s) for s in srcs]):
                src, rows, err = f.result()
                done += 1
                if err:
                    src.last_error = err
                    src.save(update_fields=["last_error"])
                    continue
                n_new = save_jobs(src, rows, now)
                src.last_fetched_at, src.last_count, src.last_error = now, len(rows), ""
                src.save(update_fields=["last_fetched_at", "last_count", "last_error"])
                _set(run, fetched=run.fetched + len(rows), new_jobs=run.new_jobs + n_new,
                     detail=f"Read {done}/{len(srcs)} boards · {src.name}")

        _set(run, stage="discovering", detail="Looking for company boards linked from postings…")
        found = discover_boards(settings.DISCOVER_PER_RUN)
        if found:
            _set(run, detail=f"Now following {len(found)} more companies: {', '.join(found[:6])}…")

        _set(run, stage="scoring", detail="Keyword scoring every open job for everyone…")
        rescore_all()
        matched = Match.objects.filter(job__is_open=True, role_match=True, location_ok=True).exclude(quick_tier="skip").count()
        _set(run, matched=matched)

        if ai.enabled():
            _set(run, stage="ai", detail="Claude is reading your best matches…")
            n, errs = ai_score_batch(settings.AI_SCORE_LIMIT,
                                     lambda d, t: _set(run, ai_scored=d, detail=f"Claude read {d}/{t} postings"))
            if errs:
                _set(run, error="\n".join(errs[:10]))
        _set(run, stage="done", detail="", finished_at=timezone.now())
    except Exception as e:
        log.exception("refresh failed")
        _set(run, stage="failed", error=f"{type(e).__name__}: {e}"[:2000], finished_at=timezone.now())
    finally:
        close_old_connections()


def start_refresh():
    """Start a refresh in the background unless one is already going. Returns the run."""
    with _lock:
        live = RefreshRun.objects.filter(finished_at__isnull=True).first()
        if live and live.started_at > timezone.now() - timedelta(minutes=30):
            return live
        if live:  # left over from a server that stopped mid-run
            _set(live, stage="failed", error="Server stopped during this refresh.", finished_at=timezone.now())
        run = RefreshRun.objects.create()
    threading.Thread(target=run_refresh, args=(run.pk,), daemon=True).start()
    return run
