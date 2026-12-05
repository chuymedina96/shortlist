import hashlib
import threading
from datetime import timedelta
from types import SimpleNamespace

from django.db import close_old_connections
from django.db.models import Count, F, Q
from django.db.models.functions import Coalesce
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from . import ai, applications, profiles, tracking
from .matching import quick_score
from .models import Job, Match, Person, Profile, RefreshRun, Source
from .refresh import (POSTING_FIELDS, SCORE_FIELDS, ai_score_batch, apply_score, rescore_all, rescore_person, save_jobs,
                      start_refresh)
from .serializers import (MatchDetailSerializer, MatchListSerializer, MatchUpdateSerializer, PersonSerializer,
                          ProfileSerializer, RefreshRunSerializer, SourceSerializer)
from .sources import FETCHERS, parse_board_url, parse_salary

PIPELINE = ["saved", "applied", "interviewing", "offer", "rejected"]
COLORS = ["#2b5ea7", "#2e7a4d", "#a85a17", "#5b4a8a", "#b23a2a", "#1f7a7a", "#8a6d1f", "#7a2e5b"]

# People whose search is being rebuilt right now (their profile just changed).
_scoring, _scoring_lock = set(), threading.Lock()


# ---------- who's asking ----------

def current_person(request):
    """The person this request is for: the X-Person header, else the owner. None only before anyone exists."""
    pid = request.headers.get("X-Person") or request.query_params.get("person")
    if pid and str(pid).isdigit():
        p = Person.objects.filter(pk=int(pid)).first()
        if p:
            return p
    return Person.objects.order_by("-is_owner", "created_at").first()


def person_or_400(request):
    p = current_person(request)
    if p is None:
        raise Http404("Add someone first.")
    return p


def matches_of(person):
    return Match.objects.filter(person=person).select_related("job", "job__source")


def board_qs(person):
    """Open jobs this person could actually get: right role, right place, not hidden."""
    return matches_of(person).filter(job__is_open=True, role_match=True, location_ok=True).exclude(status="hidden")


def tier_q(tier):
    # Claude's tier wins once it has read the job; until then the keyword tier stands in.
    return Q(ai_tier=tier) | (Q(ai_tier="") & Q(quick_tier=tier))


def with_score(qs):
    return qs.annotate(rank=Coalesce(F("ai_score"), F("quick_score")))


def match_for(person, job_id):
    """This person's view of a job, created (and scored) the first time they open it."""
    m = matches_of(person).filter(job_id=job_id).first()
    if m:
        return m
    job = get_object_or_404(Job.objects.select_related("source"), pk=job_id)
    t = SimpleNamespace(**{f: getattr(job, f) for f in POSTING_FIELDS})
    quick_score(t, Profile.for_person(person))
    m, _ = Match.objects.get_or_create(person=person, job=job, defaults={f: getattr(t, f) for f in SCORE_FIELDS})
    return m


# ---------- people ----------

def _rescore_in_background(person_id):
    with _scoring_lock:
        _scoring.add(person_id)

    def run():
        try:
            person = Person.objects.get(pk=person_id)
            rescore_person(person, Profile.for_person(person))
        finally:
            with _scoring_lock:
                _scoring.discard(person_id)
            close_old_connections()
    threading.Thread(target=run, daemon=True).start()


def _people_qs():
    live = Q(matches__job__is_open=True, matches__role_match=True, matches__location_ok=True) & \
        ~Q(matches__quick_tier="skip") & ~Q(matches__status="hidden")
    return Person.objects.select_related("profile").annotate(
        matches_n=Count("matches", filter=live),
        applied_n=Count("matches", filter=Q(matches__status__in=tracking.SENT)))


def _person_data(qs, many=False):
    return PersonSerializer(qs, many=many, context={"scoring": set(_scoring)}).data


@api_view(["GET", "POST"])
def people(request):
    if request.method == "POST":
        name = (request.data.get("name") or "").strip()[:60]
        if not name:
            return Response({"detail": "Add a name."}, status=400)
        first = not Person.objects.exists()
        p = Person.objects.create(name=name, color=COLORS[Person.objects.count() % len(COLORS)], is_owner=first)
        Profile.for_person(p)
        return Response(_person_data(_people_qs().get(pk=p.pk)), status=201)
    return Response(_person_data(_people_qs(), many=True))


@api_view(["GET", "PATCH", "DELETE"])
def person_detail(request, pk):
    p = get_object_or_404(_people_qs(), pk=pk)
    if request.method == "DELETE":
        if p.is_owner:
            return Response({"detail": "The owner can't be removed."}, status=400)
        p.delete()
        return Response(status=204)
    if request.method == "PATCH":
        name = (request.data.get("name") or "").strip()[:60]
        if name:
            p.name = name
            p.save(update_fields=["name"])
            Profile.objects.filter(person=p, name="").update(name=name)
    return Response(_person_data(p))


@api_view(["POST"])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def person_resume(request, pk):
    """Read an uploaded resume (or pasted text) and suggest a profile. Nothing is saved until they confirm."""
    person = get_object_or_404(Person, pk=pk)
    try:
        text = profiles.text_from_upload(request.FILES["file"]) if "file" in request.FILES \
            else (request.data.get("text") or "").strip()
    except profiles.ResumeError as e:
        return Response({"detail": str(e)}, status=400)
    if len(text) < 80:
        return Response({"detail": "Upload a resume, or paste at least a few lines about your work."}, status=400)
    owner = Profile.objects.filter(person__is_owner=True).first()
    draft = profiles.draft_profile(text, person.name, default_city=(owner.home_city if owner else "") or "Chicago")
    if ai.enabled():
        try:
            out = ai.extract_profile(text)
            draft.update({k: v for k, v in out.items() if v not in ("", [], None)}, read_by="claude")
        except Exception:
            pass  # the pattern-based guess is still a fine start
    draft.update(min_pay="", target_pay="")
    return Response(draft)


# ---------- profile ----------

@api_view(["GET", "PUT"])
def profile(request):
    person = person_or_400(request)
    p = Profile.for_person(person)
    if request.method == "GET":
        return Response(ProfileSerializer(p).data)
    s = ProfileSerializer(p, data=request.data, partial=True)
    s.is_valid(raise_exception=True)
    s.save()
    # Re-sort every open job against the new profile. Takes a little while, so it runs after we answer.
    _rescore_in_background(person.id)
    return Response(ProfileSerializer(p).data)


# ---------- jobs ----------

@api_view(["GET"])
def stats(request):
    person = person_or_400(request)
    qs = board_qs(person)
    tiers = {t: qs.filter(tier_q(t)).count() for t in ("safe", "target", "reach")}
    regions = dict(qs.exclude(tier_q("skip")).values_list("region").annotate(n=Count("id")))
    tracks = dict(qs.exclude(tier_q("skip")).values_list("track").annotate(n=Count("id")))
    mine = Match.objects.filter(person=person)
    pipe = dict(mine.filter(status__in=PIPELINE).values_list("status").annotate(n=Count("id")))
    last = RefreshRun.objects.first()
    today = timezone.localdate()
    week_start = tracking.week_start(today)
    return Response({
        "ai_enabled": ai.enabled(),
        "open_jobs": Job.objects.filter(is_open=True).count(),
        "matches": sum(tiers.values()),
        "tiers": tiers,
        "regions": regions,
        "tracks": {"tech": tracks.get("tech", 0), "adjacent": tracks.get("adjacent", 0)},
        "ai_read": qs.filter(ai_scored_at__isnull=False).count(),
        "new_this_week": qs.filter(job__first_seen_at__gte=timezone.now() - timedelta(days=7)).exclude(tier_q("skip")).count(),
        "pipeline": {k: pipe.get(k, 0) for k in PIPELINE},
        "follow_ups_due": mine.filter(status="applied", follow_up_on__lte=today).count(),
        # Calendar week (Monday on), same as the My applications page.
        "applied_this_week": sum(1 for m in mine.filter(status__in=tracking.SENT,
                                                       applied_at__gte=timezone.now() - timedelta(days=8))
                                 if tracking.local_day(m) >= week_start),
        "sources": Source.objects.filter(enabled=True).count(),
        "last_refresh": RefreshRunSerializer(last).data if last else None,
        "profile_ready": Profile.for_person(person).ready,
        "kind": Profile.for_person(person).kind,
        "scoring": person.id in _scoring,
    })


@api_view(["GET"])
def job_list(request):
    p = request.query_params
    person = person_or_400(request)
    qs = with_score(board_qs(person))
    tier = p.get("tier", "all")
    if tier in ("safe", "target", "reach", "skip"):
        qs = qs.filter(tier_q(tier))
    else:
        qs = qs.exclude(tier_q("skip"))
    if p.get("status"):
        qs = qs.filter(status=p["status"])
    elif p.get("include_tracked") != "1":
        qs = qs.filter(status="new")
    if p.get("region"):
        # "local" = home city + your other cities
        regions = {"local": ["home", "city"]}.get(p["region"], p["region"].split(","))
        qs = qs.filter(region__in=regions)
    if p.get("track") in ("tech", "adjacent"):
        qs = qs.filter(track=p["track"])
    if p.get("remote") == "1":
        qs = qs.filter(job__remote=True)
    if p.get("local") == "1":
        qs = qs.filter(job__remote=False)
    if p.get("ai") == "1":
        qs = qs.filter(ai_scored_at__isnull=False)
    if p.get("pay") == "1":
        qs = qs.filter(job__salary_max__isnull=False)
    if p.get("pay") == "fits":
        # Lists pay, and the range reaches your target without starting far above it.
        prof = Profile.for_person(person)
        t, floor = prof.target_salary or 80000, prof.min_salary or 0
        qs = qs.filter(job__salary_max__gte=floor, job__salary_min__lte=round(t * 1.25))
    if p.get("source"):
        qs = qs.filter(job__source_id=p["source"])
    if p.get("fresh"):
        since = timezone.now() - timedelta(days=int(p["fresh"]))
        qs = qs.filter(Q(job__posted_at__gte=since) | Q(job__posted_at__isnull=True, job__first_seen_at__gte=since))
    if q := p.get("q", "").strip():
        qs = qs.filter(Q(job__title__icontains=q) | Q(job__company__icontains=q) | Q(job__location__icontains=q) |
                       Q(job__description__icontains=q))
    sort = {"newest": ["-job__posted_at", "-job__first_seen_at"], "pay": ["-job__salary_max", "-rank"]}.get(
        p.get("sort"), ["-rank", "-job__posted_at"])
    qs = qs.order_by(*sort, "job_id")
    total = qs.count()
    page, size = max(1, int(p.get("page", 1))), min(100, int(p.get("size", 30)))
    rows = qs[(page - 1) * size: page * size]
    return Response({"total": total, "page": page, "results": MatchListSerializer(rows, many=True).data})


@api_view(["GET"])
def today(request):
    """A short, balanced daily list: 2 safe, 2 target, 1 reach. Never two from the same company."""
    person = person_or_400(request)
    picks, companies = [], set()
    base = with_score(board_qs(person).filter(status="new")).order_by("-rank", "-job__posted_at")
    for tier, n in (("safe", 2), ("target", 2), ("reach", 1)):
        got = 0
        for m in base.filter(tier_q(tier))[:60]:
            if m.job.company.lower() in companies:
                continue
            companies.add(m.job.company.lower())
            picks.append(m)
            got += 1
            if got == n:
                break
    return Response(MatchListSerializer(picks, many=True).data)


@api_view(["GET", "PATCH"])
def job_detail(request, pk):
    m = match_for(person_or_400(request), pk)
    if request.method == "PATCH":
        s = MatchUpdateSerializer(m, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        new_status = s.validated_data.get("status")
        if new_status and new_status != m.status:
            m.status_changed_at = timezone.now()
            # Jumping straight to interviewing/offer still means it went out; keep it countable by week.
            if new_status in ("applied", "interviewing", "offer") and not m.applied_at \
                    and "applied_at" not in s.validated_data:
                m.applied_at = timezone.now()
                if new_status == "applied":
                    # Most teams answer within a week or never; nudge yourself to follow up.
                    s.validated_data.setdefault("follow_up_on", timezone.localdate() + timedelta(days=7))
        s.save()
        m.save(update_fields=["status_changed_at", "applied_at"])
    return Response(MatchDetailSerializer(m).data)


@api_view(["GET"])
def job_file(request, pk, kind):
    """Open the exact resume / cover letter PDF that was sent for this job (the owner's own files)."""
    if not person_or_400(request).is_owner:
        raise Http404("No file")
    job = get_object_or_404(Job, pk=pk)
    d = applications.find_folder(job)
    name = {"resume": applications.RESUME_PDF, "cover": applications.COVER_PDF}.get(kind)
    if not d or not name or not (d / name).exists():
        raise Http404("No file")
    return FileResponse(open(d / name, "rb"), content_type="application/pdf", filename=f"{d.name}-{name}")


def _ai_call(fn):
    try:
        return fn(), None
    except ai.AIUnavailable as e:
        return None, Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        return None, Response({"detail": f"Claude call failed: {type(e).__name__}: {e}"[:500]},
                              status=status.HTTP_502_BAD_GATEWAY)


@api_view(["POST"])
def job_score(request, pk):
    person = person_or_400(request)
    m = match_for(person, pk)
    out, err = _ai_call(lambda: ai.score_job(Profile.for_person(person), m.job))
    if err:
        return err
    apply_score(m, out)
    return Response(MatchDetailSerializer(m).data)


@api_view(["POST"])
def job_kit(request, pk):
    person = person_or_400(request)
    m = match_for(person, pk)
    kit, err = _ai_call(lambda: ai.build_kit(Profile.for_person(person), m.job, m))
    if err:
        return err
    m.kit, m.kit_made_at = kit, timezone.now()
    m.save(update_fields=["kit", "kit_made_at"])
    return Response(MatchDetailSerializer(m).data)


@api_view(["POST"])
def job_manual(request):
    """A job from LinkedIn, Indeed, a referral, anywhere: paste the link and the description."""
    person = person_or_400(request)
    d = request.data
    url, desc = (d.get("url") or "").strip(), (d.get("description") or "").strip()
    title, company = (d.get("title") or "").strip(), (d.get("company") or "").strip()
    if not (url and title and company):
        return Response({"detail": "Link, title and company are required."}, status=400)
    src, _ = Source.objects.get_or_create(kind="manual", slug="", defaults={"name": "Added by hand"})
    loc = (d.get("location") or "").strip()
    job, _ = Job.objects.update_or_create(
        source=src, external_id=hashlib.sha1(url.encode()).hexdigest()[:20],
        defaults=dict(company=company[:160], title=title[:300], url=url[:600], description=desc, location=loc[:300],
                      remote=bool(d.get("remote")) or "remote" in loc.lower(), last_seen_at=timezone.now(), is_open=True))
    job.salary_text, job.salary_min, job.salary_max = parse_salary(desc)
    job.save()
    prof = Profile.for_person(person)
    t = SimpleNamespace(**{f: getattr(job, f) for f in POSTING_FIELDS})
    quick_score(t, prof)
    t.role_match = t.location_ok = True  # you picked it, so it always shows
    m, _ = Match.objects.update_or_create(person=person, job=job, defaults={f: getattr(t, f) for f in SCORE_FIELDS})
    if ai.enabled():
        out, _err = _ai_call(lambda: ai.score_job(prof, job))
        if out:
            apply_score(m, out)
    return Response(MatchDetailSerializer(m).data, status=201)


@api_view(["POST"])
def score_more(request):
    n = min(100, int(request.data.get("count", 20)))
    if not ai.enabled():
        return Response({"detail": "Add ANTHROPIC_API_KEY to backend/.env to turn on AI scoring."}, status=400)
    done, errors = ai_score_batch(n, person=person_or_400(request))
    return Response({"scored": done, "errors": errors[:5]})


@api_view(["GET"])
def pipeline(request):
    qs = matches_of(person_or_400(request)).filter(status__in=PIPELINE).order_by("-status_changed_at")
    data = {k: [] for k in PIPELINE}
    for m in qs:
        data[m.status].append(MatchListSerializer(m).data)
    return Response(data)


@api_view(["GET"])
def applications_list(request):
    """Applications you've sent, filtered by time period and more, with weekly counts and a period summary."""
    p, today = request.query_params, timezone.localdate()
    jobs = tracking.filter_jobs(matches_of(person_or_400(request)), p, today)
    lo, hi, label = tracking.resolve_range(p, today)
    picked = [j for j in jobs if tracking.in_range(tracking.local_day(j), lo, hi)]
    prev = tracking.previous_range(lo, hi)
    prev_total = sum(1 for j in jobs if tracking.in_range(tracking.local_day(j), *prev)) if prev else None
    sort = p.get("sort")
    if sort == "company":
        picked.sort(key=lambda j: (j.job.company.lower(), -j.applied_at.timestamp()))
    elif sort == "oldest":
        picked.sort(key=lambda j: j.applied_at)
    else:
        picked.sort(key=lambda j: j.applied_at, reverse=True)
    days_with_apps = sorted({tracking.local_day(j) for j in jobs})
    return Response({
        "range": {"from": lo and lo.isoformat(), "to": hi and hi.isoformat(), "label": label},
        "summary": {**tracking.summarize(picked), "previous": prev_total,
                    "active_days": len({tracking.local_day(j) for j in picked})},
        "all_time": len(jobs),
        "streak": tracking.streak(days_with_apps, today),
        "weeks": tracking.weekly(jobs, today, weeks=min(26, max(4, int(p.get("weeks", 12))))),
        "days": tracking.daily(picked, lo, hi),
        "facets": tracking.facets(picked),
        "results": MatchListSerializer(picked, many=True).data,
    })


# ---------- boards ----------

@api_view(["GET", "POST"])
def sources(request):
    if request.method == "POST":
        url = (request.data.get("url") or "").strip()
        parsed = parse_board_url(url)
        if not parsed:
            return Response({"detail": "Paste a company's Greenhouse, Lever or Ashby job board link, e.g. "
                                       "https://jobs.ashbyhq.com/linear"}, status=400)
        kind, slug = parsed
        try:
            rows = list(FETCHERS[kind](slug, slug))
        except Exception as e:
            return Response({"detail": f"Couldn't read that board ({type(e).__name__})."}, status=400)
        name = (request.data.get("name") or "").strip() or (rows[0]["company"] if rows and kind == "greenhouse" else slug.replace("-", " ").title())
        src, _ = Source.objects.update_or_create(kind=kind, slug=slug, defaults={"name": name, "enabled": True})
        save_jobs(src, rows, timezone.now())
        src.last_fetched_at, src.last_count = timezone.now(), len(rows)
        src.save()
        rescore_all()
        return Response(SourceSerializer(src).data, status=201)
    person = current_person(request)
    counts = Source.objects.annotate(
        open_jobs=Count("jobs", filter=Q(jobs__is_open=True)),
        matches=Count("jobs__matches", filter=Q(jobs__is_open=True, jobs__matches__person=person,
                                                jobs__matches__role_match=True, jobs__matches__location_ok=True) &
                      ~Q(jobs__matches__quick_tier="skip")))
    return Response(SourceSerializer(counts.order_by("-matches", "name"), many=True).data)


@api_view(["PATCH"])
def source_detail(request, pk):
    src = get_object_or_404(Source, pk=pk)
    src.enabled = bool(request.data.get("enabled", src.enabled))
    src.save(update_fields=["enabled"])
    return Response(SourceSerializer(src).data)


@api_view(["GET", "POST"])
def refresh(request):
    if request.method == "POST":
        return Response(RefreshRunSerializer(start_refresh()).data, status=202)
    last = RefreshRun.objects.first()
    return Response(RefreshRunSerializer(last).data if last else None)
