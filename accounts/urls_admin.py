from django.urls import path

from accounts.views import UsersView

urlpatterns = [path("users", UsersView.as_view())]
