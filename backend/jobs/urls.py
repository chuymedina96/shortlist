from django.urls import path

from . import views

urlpatterns = [
    path("people/", views.people),
    path("people/<int:pk>/", views.person_detail),
    path("people/<int:pk>/resume/", views.person_resume),
    path("profile/", views.profile),
    path("stats/", views.stats),
    path("today/", views.today),
    path("jobs/", views.job_list),
    path("jobs/manual/", views.job_manual),
    path("jobs/score-more/", views.score_more),
    path("jobs/<int:pk>/", views.job_detail),
    path("jobs/<int:pk>/score/", views.job_score),
    path("jobs/<int:pk>/kit/", views.job_kit),
    path("jobs/<int:pk>/file/<str:kind>/", views.job_file),
    path("pipeline/", views.pipeline),
    path("applications/", views.applications_list),
    path("sources/", views.sources),
    path("sources/<int:pk>/", views.source_detail),
    path("refresh/", views.refresh),
]
