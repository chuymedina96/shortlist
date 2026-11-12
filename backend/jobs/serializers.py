from rest_framework import serializers

from .models import Job, Profile, RefreshRun, Source


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        exclude = ["id"]
        read_only_fields = ["updated_at"]


class SourceSerializer(serializers.ModelSerializer):
    open_jobs = serializers.IntegerField(read_only=True, default=0)
    matches = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Source
        fields = ["id", "kind", "slug", "name", "enabled", "discovered", "last_fetched_at", "last_count", "last_error",
                  "open_jobs", "matches"]
        read_only_fields = ["last_fetched_at", "last_count", "last_error"]


class JobListSerializer(serializers.ModelSerializer):
    score = serializers.IntegerField(read_only=True)
    tier = serializers.CharField(read_only=True)
    source_name = serializers.CharField(source="source.name", read_only=True)
    source_kind = serializers.CharField(source="source.kind", read_only=True)
    has_kit = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = ["id", "company", "title", "location", "remote", "url", "salary_text", "salary_min", "salary_max",
                  "posted_at", "first_seen_at", "is_open", "score", "tier", "quick_score", "quick_tier", "ai_score",
                  "ai_tier", "ai_summary", "ai_reasons", "ai_gaps", "ai_red_flags", "years_required", "status",
                  "region", "quick_notes",
                  "applied_at", "follow_up_on", "source_name", "source_kind", "has_kit", "status_changed_at"]

    def get_has_kit(self, obj):
        return bool(obj.kit)


class JobDetailSerializer(JobListSerializer):
    class Meta(JobListSerializer.Meta):
        fields = JobListSerializer.Meta.fields + ["description", "ai_keywords", "ai_scored_at", "kit", "kit_made_at",
                                                  "notes", "role_match", "location_ok"]


class JobUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Job
        fields = ["status", "notes", "follow_up_on"]


class RefreshRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = RefreshRun
        fields = "__all__"
