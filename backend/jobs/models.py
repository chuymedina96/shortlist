from django.db import models
from django.utils import timezone


class Person(models.Model):
    """Someone using Shortlist. Each person has their own profile, matches and applications;
    the jobs themselves are shared, so the boards are only read once for everyone."""
    name = models.CharField(max_length=60)
    color = models.CharField(max_length=16, blank=True)
    # The owner's tailored resumes live in ../applications; nobody else sees them.
    is_owner = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_owner", "created_at"]

    def __str__(self):
        return self.name


class Profile(models.Model):
    """One person's search: everything the scorer and the apply kit know about them."""
    person = models.OneToOneField(Person, on_delete=models.CASCADE, null=True, related_name="profile")
    # "tech": software/IT, uses the engineering-tuned matcher. "general": any other field.
    kind = models.CharField(max_length=10, default="tech", choices=[("tech", "Tech"), ("general", "General")])
    name = models.CharField(max_length=120, blank=True)
    headline = models.CharField(max_length=200, blank=True)
    resume_text = models.TextField(blank=True)
    # Role families you want, e.g. "DevOps Engineer", "Platform Engineer", "Backend Engineer".
    target_roles = models.JSONField(default=list, blank=True)
    skills = models.JSONField(default=list, blank=True)
    years_experience = models.PositiveSmallIntegerField(default=0)
    home_city = models.CharField(max_length=80, default="Chicago")
    # Other cities you'd work in or move to. Home city still ranks first.
    target_cities = models.JSONField(default=list, blank=True)
    remote_ok = models.BooleanField(default=True)
    # "global": any remote job, anywhere. "us": remote jobs open to the US only.
    remote_scope = models.CharField(max_length=10, default="global", choices=[("global", "Anywhere"), ("us", "US only")])
    hybrid_ok = models.BooleanField(default=True)
    min_salary = models.PositiveIntegerField(default=0, help_text="Yearly USD. Jobs paying less sink. 0 = no floor.")
    target_salary = models.PositiveIntegerField(default=0, help_text="Yearly USD you're aiming for. Ranges far above "
                                                "it usually want more years than you have.")
    open_regions = models.JSONField(default=list, blank=True, help_text='e.g. ["Latin America"]')
    # Anything Claude should weigh: "employment gap since 2024, building my own startup", "no clearance".
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def for_person(cls, person):
        return cls.objects.get_or_create(person=person, defaults={"name": person.name})[0]

    @property
    def ready(self):
        return bool(self.target_roles and (self.resume_text.strip() or self.skills))


class Source(models.Model):
    """A place jobs come from: one company's career board, or a whole feed (Remotive, HN)."""
    KINDS = [(k, k) for k in ("greenhouse", "lever", "ashby", "remotive", "hn", "remoteok", "himalayas", "jobicy",
                              "workingnomads", "weworkremotely", "workable", "adzuna", "usajobs", "getonbrd", "manual")]
    kind = models.CharField(max_length=20, choices=KINDS)
    slug = models.CharField(max_length=120, blank=True, help_text="Board name in the ATS URL, or a feed category.")
    name = models.CharField(max_length=120)
    enabled = models.BooleanField(default=True)
    last_fetched_at = models.DateTimeField(null=True, blank=True)
    last_count = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)
    discovered = models.BooleanField(default=False, help_text="Found through a link in another posting.")

    class Meta:
        unique_together = [("kind", "slug")]
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.kind})"


class Job(models.Model):
    """One posting, shared by everyone. How it fits a given person lives in Match."""
    source = models.ForeignKey(Source, on_delete=models.CASCADE, related_name="jobs")
    external_id = models.CharField(max_length=200)
    company = models.CharField(max_length=160)
    title = models.CharField(max_length=300)
    location = models.CharField(max_length=300, blank=True)
    remote = models.BooleanField(default=False)
    url = models.URLField(max_length=600)
    description = models.TextField(blank=True)
    salary_text = models.CharField(max_length=200, blank=True)
    salary_min = models.PositiveIntegerField(null=True, blank=True)
    salary_max = models.PositiveIntegerField(null=True, blank=True)
    posted_at = models.DateTimeField(null=True, blank=True)
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    is_open = models.BooleanField(default=True, help_text="False once it drops off the board.")

    class Meta:
        unique_together = [("source", "external_id")]
        indexes = [models.Index(fields=["is_open"])]

    def __str__(self):
        return f"{self.title} @ {self.company}"


class RefreshRun(models.Model):
    """One press of Refresh: pull every board, score, then let Claude read the best ones."""
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    stage = models.CharField(max_length=40, default="starting")
    detail = models.CharField(max_length=300, blank=True)
    fetched = models.PositiveIntegerField(default=0)
    new_jobs = models.PositiveIntegerField(default=0)
    matched = models.PositiveIntegerField(default=0)
    ai_scored = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]


class Match(models.Model):
    """How one job looks to one person: their score for it, and what they've done about it.
    Only kept for jobs that fit their roles, or that they've saved, applied to or hidden."""
    TIERS = [("safe", "Safe"), ("target", "Target"), ("reach", "Reach"), ("skip", "Skip")]
    STATUSES = [("new", "New"), ("saved", "Saved"), ("applied", "Applied"), ("interviewing", "Interviewing"),
                ("offer", "Offer"), ("rejected", "Rejected"), ("hidden", "Hidden")]

    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="matches")
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="matches")

    # Free keyword score: decides which jobs are even worth showing to Claude.
    quick_score = models.PositiveSmallIntegerField(default=0)
    quick_tier = models.CharField(max_length=10, choices=TIERS, blank=True)
    years_required = models.PositiveSmallIntegerField(null=True, blank=True)
    role_match = models.BooleanField(default=False, help_text="Title is one of their target roles.")
    location_ok = models.BooleanField(default=False)
    region = models.CharField(max_length=20, blank=True)
    # "tech": one of their main roles. "adjacent": a support/analyst/IT job their skills carry over to.
    # "agency": hand-added recruiting agency entries, never re-scored.
    track = models.CharField(max_length=10, blank=True)
    quick_notes = models.JSONField(default=list, blank=True)

    # Claude's read. Empty until scored.
    ai_score = models.PositiveSmallIntegerField(null=True, blank=True)
    ai_tier = models.CharField(max_length=10, choices=TIERS, blank=True)
    ai_summary = models.TextField(blank=True)
    ai_reasons = models.JSONField(default=list, blank=True)
    ai_gaps = models.JSONField(default=list, blank=True)
    ai_red_flags = models.JSONField(default=list, blank=True)
    ai_keywords = models.JSONField(default=list, blank=True)
    ai_scored_at = models.DateTimeField(null=True, blank=True)

    # Their pipeline.
    status = models.CharField(max_length=20, choices=STATUSES, default="new")
    applied_at = models.DateTimeField(null=True, blank=True)
    follow_up_on = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    kit = models.JSONField(default=dict, blank=True)
    kit_made_at = models.DateTimeField(null=True, blank=True)
    # Interview logistics ({when, link, with, stage, notes}) and free-form prep notes (markdown).
    interview = models.JSONField(default=dict, blank=True)
    prep = models.TextField(blank=True)
    status_changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [("person", "job")]
        indexes = [models.Index(fields=["person", "role_match", "location_ok"]),
                   models.Index(fields=["person", "status"]), models.Index(fields=["person", "quick_score"])]

    def __str__(self):
        return f"{self.person}: {self.job}"

    @property
    def score(self):
        return self.ai_score if self.ai_score is not None else self.quick_score

    @property
    def tier(self):
        return self.ai_tier or self.quick_tier
