from rest_framework import serializers

from . import applications
from .brief import make_brief
from .models import Match, Person, Profile, RefreshRun, Source


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        exclude = ["id", "person"]
        read_only_fields = ["updated_at"]


class SourceSerializer(serializers.ModelSerializer):
    open_jobs = serializers.IntegerField(read_only=True, default=0)
    matches = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Source
        fields = ["id", "kind", "slug", "name", "enabled", "discovered", "last_fetched_at", "last_count", "last_error",
                  "open_jobs", "matches"]
        read_only_fields = ["last_fetched_at", "last_count", "last_error"]


class PersonSerializer(serializers.ModelSerializer):
    ready = serializers.SerializerMethodField()
    matches = serializers.IntegerField(source="matches_n", read_only=True, default=0)
    applied = serializers.IntegerField(source="applied_n", read_only=True, default=0)
    scoring = serializers.SerializerMethodField()

    class Meta:
        model = Person
        fields = ["id", "name", "color", "is_owner", "ready", "matches", "applied", "scoring", "created_at"]
        read_only_fields = ["is_owner", "created_at"]

    def get_ready(self, obj):
        return hasattr(obj, "profile") and obj.profile.ready

    def get_scoring(self, obj):
        return obj.id in self.context.get("scoring", ())


# One job as one person sees it. The id is the job's id, so links and the panel keep working per job.
JOB_FIELDS = ["company", "title", "location", "remote", "url", "salary_text", "salary_min", "salary_max", "posted_at",
              "first_seen_at", "is_open"]


class MatchListSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="job_id", read_only=True)
    # Posting details come from the shared job.
    company = serializers.CharField(source="job.company", read_only=True)
    title = serializers.CharField(source="job.title", read_only=True)
    location = serializers.CharField(source="job.location", read_only=True)
    remote = serializers.BooleanField(source="job.remote", read_only=True)
    url = serializers.CharField(source="job.url", read_only=True)
    salary_text = serializers.CharField(source="job.salary_text", read_only=True)
    salary_min = serializers.IntegerField(source="job.salary_min", read_only=True)
    salary_max = serializers.IntegerField(source="job.salary_max", read_only=True)
    posted_at = serializers.DateTimeField(source="job.posted_at", read_only=True)
    first_seen_at = serializers.DateTimeField(source="job.first_seen_at", read_only=True)
    is_open = serializers.BooleanField(source="job.is_open", read_only=True)
    score = serializers.IntegerField(read_only=True)
    tier = serializers.CharField(read_only=True)
    source_name = serializers.CharField(source="job.source.name", read_only=True)
    source_kind = serializers.CharField(source="job.source.kind", read_only=True)
    has_kit = serializers.SerializerMethodField()

    class Meta:
        model = Match
        fields = ["id", *JOB_FIELDS, "score", "tier", "quick_score", "quick_tier", "ai_score", "ai_tier", "ai_summary",
                  "ai_reasons", "ai_gaps", "ai_red_flags", "years_required", "status", "region", "track", "quick_notes",
                  "applied_at", "follow_up_on", "source_name", "source_kind", "has_kit", "status_changed_at"]

    def get_has_kit(self, obj):
        return bool(obj.kit)



class MatchDetailSerializer(MatchListSerializer):
    description = serializers.CharField(source="job.description", read_only=True)
    materials = serializers.SerializerMethodField()
    log_entry = serializers.SerializerMethodField()
    brief = serializers.SerializerMethodField()

    class Meta(MatchListSerializer.Meta):
        fields = MatchListSerializer.Meta.fields + ["description", "ai_keywords", "ai_scored_at", "kit", "kit_made_at",
                                                    "notes", "role_match", "location_ok", "interview", "prep",
                                                    "materials", "log_entry", "brief"]

    def _mine(self, obj):
        # Tailored resumes and the application log are the owner's own files.
        return obj.person.is_owner and obj.status in ("applied", "interviewing", "offer", "rejected")

    def get_materials(self, obj):
        return applications.materials(obj.job) if self._mine(obj) else None

    def get_brief(self, obj):
        return make_brief(obj.job) if obj.job.description else {}

    def get_log_entry(self, obj):
        return applications.log_entry(obj.job) if self._mine(obj) else ""


class MatchUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Match
        fields = ["status", "notes", "follow_up_on", "interview", "prep", "applied_at"]


class RefreshRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = RefreshRun
        fields = "__all__"
