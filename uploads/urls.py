from django.urls import path

from uploads.views import UploadsView

urlpatterns = [path("uploads", UploadsView.as_view())]
