from django.urls import re_path

from store.views.base import StoreNotFound

urlpatterns = [
    re_path(r"^.*$", StoreNotFound.as_view()),
]
