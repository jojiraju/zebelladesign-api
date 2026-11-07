from django.urls import path

from reports.views import DailyStatsView, EventList

urlpatterns = [
    path("stats/daily", DailyStatsView.as_view()),
    path("events", EventList.as_view()),
]
