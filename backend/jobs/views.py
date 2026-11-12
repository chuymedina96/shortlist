import hashlib
import threading
from datetime import timedelta

from django.db import close_old_connections
from django.db.models import Count, F, Q
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import ai
from .matching import quick_score
from .models import Job, Profile, RefreshRun, Source
from .refresh import ai_score_batch, apply_score, rescore_all, save_jobs, start_refresh
from .serializers import (JobDetailSerializer, JobListSerializer, JobUpdateSerializer, ProfileSerializer,
                          RefreshRunSerializer, SourceSerializer)
from .sources import FETCHERS, parse_board_url, parse_salary

PIPELINE = ["saved", "applied", "interviewing", "offer", "rejected"]


def board_qs():
    """Open jobs you could actually get: right role, right place, not hidden."""
    return Job.objects.filter(is_open=True, role_match=True, location_ok=True).exclude(status="hidden") \
        .select_related("source")


def tier_q(tier):
    # Claude's tier wins once it has read the job; until then the keyword tier stands in.
    return Q(ai_tier=tier) | (Q(ai_tier="") & Q(quick_tier=tier))


def with_score(qs):
    return qs.annotate(rank=Coalesce(F("ai_score"), F("quick_score")))


@api_view(["GET", "PUT"])
def profile(request):
    p = Profile.get()
    if request.method == "GET":
        return Response(ProfileSerializer(p).data)
    s = ProfileSerializer(p, data=request.data, partial=True)
    s.is_valid(raise_exception=True)
    s.save()
    # Re-sort every open job against the new profile. ~10s on 25k jobs, so it runs after we answer.
    threading.Thread(target=_rescore_in_background, daemon=True).start()
    return Response(ProfileSerializer(p).data)


def _rescore_in_background():
    try:
        rescore_all()
    finally:
        close_old_connections()


@api_view(["GET"])
def stats(request):
    qs = board_qs()
    tiers = {t: qs.filter(tier_q(t)).count() for t in ("safe", "target", "reach")}
    regions = dict(qs.exclude(tier_q("skip")).values_list("region").annotate(n=Count("id")))
    pipe = dict(Job.objects.filter(status__in=PIPELINE).values_list("status").annotate(n=Count("id")))
    last = RefreshRun.objects.first()
    today = timezone.localdate()
    return Response({
        "ai_enabled": ai.enabled(),
        "open_jobs": Job.objects.filter(is_open=True).count(),
        "matches": sum(tiers.values()),
        "tiers": tiers,
        "regions": regions,
        "ai_read": qs.filter(ai_scored_at__isnull=False).count(),
        "new_this_week": qs.filter(first_seen_at__gte=timezone.now() - timedelta(days=7)).exclude(tier_q("skip")).count(),
        "pipeline": {k: pipe.get(k, 0) for k in PIPELINE},
        "follow_ups_due": Job.objects.filter(status="applied", follow_up_on__lte=today).count(),
        "applied_this_week": Job.objects.filter(applied_at__gte=timezone.now() - timedelta(days=7)).count(),
        "sources": Source.objects.filter(enabled=True).count(),
        "last_refresh": RefreshRunSerializer(last).data if last else None,
        "profile_ready": bool(Profile.get().resume_text.strip()),
    })


@api_view(["GET"])
def job_list(request):
    p = request.query_params
    qs = with_score(board_qs())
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
    if p.get("remote") == "1":
        qs = qs.filter(remote=True)
    if p.get("local") == "1":
        qs = qs.filter(remote=False)
    if p.get("ai") == "1":
        qs = qs.filter(ai_scored_at__isnull=False)
    if p.get("pay") == "1":
        qs = qs.filter(salary_max__isnull=False)
    if p.get("pay") == "fits":
        # Lists pay, and the range reaches your target without starting far above it.
        prof = Profile.get()
        t, floor = prof.target_salary or 80000, prof.min_salary or 0
        qs = qs.filter(salary_max__gte=floor, salary_min__lte=round(t * 1.25))
    if p.get("source"):
        qs = qs.filter(source_id=p["source"])
    if p.get("fresh"):
        qs = qs.filter(Q(posted_at__gte=timezone.now() - timedelta(days=int(p["fresh"]))) |
                       Q(posted_at__isnull=True, first_seen_at__gte=timezone.now() - timedelta(days=int(p["fresh"]))))
    if q := p.get("q", "").strip():
        qs = qs.filter(Q(title__icontains=q) | Q(company__icontains=q) | Q(location__icontains=q) | Q(description__icontains=q))
    sort = {"newest": ["-posted_at", "-first_seen_at"], "pay": ["-salary_max", "-rank"]}.get(p.get("sort"), ["-rank", "-posted_at"])
    qs = qs.order_by(*sort, "id")
    total = qs.count()
    page, size = max(1, int(p.get("page", 1))), min(100, int(p.get("size", 30)))
    rows = qs[(page - 1) * size: page * size]
    return Response({"total": total, "page": page, "results": JobListSerializer(rows, many=True).data})


@api_view(["GET"])
def today(request):
    """A short, balanced daily list: 2 safe, 2 target, 1 reach. Never two from the same company."""
    picks, companies = [], set()
    base = with_score(board_qs().filter(status="new")).order_by("-rank", "-posted_at")
    for tier, n in (("safe", 2), ("target", 2), ("reach", 1)):
        got = 0
        for j in base.filter(tier_q(tier))[:60]:
            if j.company.lower() in companies:
                continue
            companies.add(j.company.lower())
            picks.append(j)
            got += 1
            if got == n:
                break
    return Response(JobListSerializer(picks, many=True).data)


@api_view(["GET", "PATCH"])
def job_detail(request, pk):
    job = get_object_or_404(Job.objects.select_related("source"), pk=pk)
    if request.method == "PATCH":
        s = JobUpdateSerializer(job, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        new_status = s.validated_data.get("status")
        if new_status and new_status != job.status:
            job.status_changed_at = timezone.now()
            if new_status == "applied" and not job.applied_at:
                job.applied_at = timezone.now()
                # Most teams answer within a week or never; nudge yourself to follow up.
                s.validated_data.setdefault("follow_up_on", timezone.localdate() + timedelta(days=7))
        s.save()
        job.save(update_fields=["status_changed_at", "applied_at"])
    return Response(JobDetailSerializer(job).data)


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
    job = get_object_or_404(Job.objects.select_related("source"), pk=pk)
    out, err = _ai_call(lambda: ai.score_job(Profile.get(), job))
    if err:
        return err
    apply_score(job, out)
    return Response(JobDetailSerializer(job).data)


@api_view(["POST"])
def job_kit(request, pk):
    job = get_object_or_404(Job.objects.select_related("source"), pk=pk)
    kit, err = _ai_call(lambda: ai.build_kit(Profile.get(), job))
    if err:
        return err
    job.kit, job.kit_made_at = kit, timezone.now()
    job.save(update_fields=["kit", "kit_made_at"])
    return Response(JobDetailSerializer(job).data)


@api_view(["POST"])
def job_manual(request):
    """A job from LinkedIn, Indeed, a referral, anywhere: paste the link and the description."""
    d = request.data
    url, desc = (d.get("url") or "").strip(), (d.get("description") or "").strip()
    title, company = (d.get("title") or "").strip(), (d.get("company") or "").strip()
    if not (url and title and company):
        return Response({"detail": "Link, title and company are required."}, status=400)
    src, _ = Source.objects.get_or_create(kind="manual", slug="", defaults={"name": "Added by you"})
    loc = (d.get("location") or "").strip()
    job, _ = Job.objects.update_or_create(
        source=src, external_id=hashlib.sha1(url.encode()).hexdigest()[:20],
        defaults=dict(company=company[:160], title=title[:300], url=url[:600], description=desc, location=loc[:300],
                      remote=bool(d.get("remote")) or "remote" in loc.lower(), last_seen_at=timezone.now(), is_open=True))
    job.salary_text, job.salary_min, job.salary_max = parse_salary(desc)
    quick_score(job, Profile.get())
    job.role_match = job.location_ok = True  # you picked it, so it always shows
    job.save()
    if ai.enabled():
        out, _err = _ai_call(lambda: ai.score_job(Profile.get(), job))
        if out:
            apply_score(job, out)
    return Response(JobDetailSerializer(job).data, status=201)


@api_view(["POST"])
def score_more(request):
    n = min(100, int(request.data.get("count", 20)))
    if not ai.enabled():
        return Response({"detail": "Add ANTHROPIC_API_KEY to backend/.env to turn on AI scoring."}, status=400)
    done, errors = ai_score_batch(n)
    return Response({"scored": done, "errors": errors[:5]})


@api_view(["GET"])
def pipeline(request):
    qs = Job.objects.filter(status__in=PIPELINE).select_related("source").order_by("-status_changed_at")
    data = {k: [] for k in PIPELINE}
    for j in qs:
        data[j.status].append(JobListSerializer(j).data)
    return Response(data)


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
    counts = Source.objects.annotate(
        open_jobs=Count("jobs", filter=Q(jobs__is_open=True)),
        matches=Count("jobs", filter=Q(jobs__is_open=True, jobs__role_match=True, jobs__location_ok=True) &
                      ~Q(jobs__quick_tier="skip")))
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
