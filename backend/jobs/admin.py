from django.contrib import admin

from .models import Job, Profile, RefreshRun, Source


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ["title", "company", "location", "quick_score", "ai_score", "ai_tier", "status", "is_open"]
    list_filter = ["status", "ai_tier", "quick_tier", "is_open", "source__kind"]
    search_fields = ["title", "company"]


admin.site.register([Profile, Source, RefreshRun])
