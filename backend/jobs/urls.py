from django.urls import path

from . import views

urlpatterns = [
    path("profile/", views.profile),
    path("stats/", views.stats),
    path("today/", views.today),
    path("jobs/", views.job_list),
    path("jobs/manual/", views.job_manual),
    path("jobs/score-more/", views.score_more),
    path("jobs/<int:pk>/", views.job_detail),
    path("jobs/<int:pk>/score/", views.job_score),
    path("jobs/<int:pk>/kit/", views.job_kit),
    path("pipeline/", views.pipeline),
    path("sources/", views.sources),
    path("sources/<int:pk>/", views.source_detail),
    path("refresh/", views.refresh),
]
