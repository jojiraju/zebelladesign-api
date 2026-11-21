from django.urls import path, re_path

from store.views import auth
from store.views.base import StoreNotFound

urlpatterns = [
    path("auth/register", auth.RegisterView.as_view()),
    path("auth/login", auth.LoginView.as_view()),
    path("auth/me", auth.MeView.as_view()),
    path("auth/logout", auth.LogoutView.as_view()),
    path("auth/password-reset", auth.PasswordResetView.as_view()),
    path("auth/password-reset/confirm", auth.PasswordResetConfirmView.as_view()),
    path("auth/resend-verification", auth.ResendVerificationView.as_view()),
    path("me/profile", auth.ProfileView.as_view()),
    re_path(r"^.*$", StoreNotFound.as_view()),
]
