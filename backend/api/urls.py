from django.urls import path

from . import views

urlpatterns = [
    path("session/", views.start_session, name="start-session"),
    path("jobs/", views.jobs_collection, name="jobs-collection"),
    path("jobs/<uuid:job_id>/", views.job_detail, name="job-detail"),
    path("jobs/<uuid:job_id>/result/", views.job_result, name="job-result"),
]
