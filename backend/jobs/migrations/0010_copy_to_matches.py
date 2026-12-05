"""Shortlist used to be one person's. Make that person the owner and move every per-person field off Job into Match."""
from django.db import migrations
from django.db.models import Q

FIELDS = ["quick_score", "quick_tier", "years_required", "role_match", "location_ok", "region", "track", "quick_notes",
          "ai_score", "ai_tier", "ai_summary", "ai_reasons", "ai_gaps", "ai_red_flags", "ai_keywords", "ai_scored_at",
          "status", "applied_at", "follow_up_on", "notes", "kit", "kit_made_at", "interview", "prep",
          "status_changed_at"]


def forward(apps, schema_editor):
    Person, Profile, Job, Match = (apps.get_model("jobs", m) for m in ("Person", "Profile", "Job", "Match"))
    profile = Profile.objects.order_by("id").first()
    if profile is None and not Job.objects.exclude(status="new").exists():
        return  # fresh install: nothing to move
    name = ((profile.name if profile else "") or "Me").split()[0]
    owner = Person.objects.create(name=name, color="#2b5ea7", is_owner=True)
    if profile:
        profile.person = owner
        profile.save(update_fields=["person"])
    keep = (Q(role_match=True) | ~Q(status="new") | Q(ai_scored_at__isnull=False) | Q(track="agency"))
    batch = []
    for job in Job.objects.filter(keep).only("id", *FIELDS).iterator(chunk_size=2000):
        batch.append(Match(person=owner, job_id=job.id, **{f: getattr(job, f) for f in FIELDS}))
        if len(batch) >= 2000:
            Match.objects.bulk_create(batch)
            batch = []
    Match.objects.bulk_create(batch)


def backward(apps, schema_editor):
    Person, Job, Match = (apps.get_model("jobs", m) for m in ("Person", "Job", "Match"))
    owner = Person.objects.filter(is_owner=True).first()
    if not owner:
        return
    for m in Match.objects.filter(person=owner).iterator(chunk_size=2000):
        Job.objects.filter(id=m.job_id).update(**{f: getattr(m, f) for f in FIELDS})


class Migration(migrations.Migration):
    dependencies = [("jobs", "0009_people_and_matches")]
    operations = [migrations.RunPython(forward, backward)]
