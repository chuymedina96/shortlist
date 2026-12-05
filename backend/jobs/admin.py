from django.contrib import admin

from .models import Job, Match, Person, Profile, RefreshRun, Source


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ["title", "company", "location", "is_open", "first_seen_at"]
    list_filter = ["is_open", "source__kind"]
    search_fields = ["title", "company"]


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = ["job", "person", "quick_score", "ai_score", "quick_tier", "status", "applied_at"]
    list_filter = ["person", "status", "quick_tier", "track"]
    search_fields = ["job__title", "job__company"]
    raw_id_fields = ["job"]


admin.site.register([Person, Profile, Source, RefreshRun])
