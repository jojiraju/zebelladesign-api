from django.urls import path
from rest_framework.routers import SimpleRouter

from content import views

router = SimpleRouter(trailing_slash=False)
router.register("banners", views.BannerViewSet, basename="banner")
router.register("advertisements", views.AdvertisementViewSet, basename="advertisement")
router.register("testimonials", views.TestimonialViewSet, basename="testimonial")

urlpatterns = [
    path(
        "content/homepage",
        views.DocumentView.as_view(key="homepage", audit_action="homepageContent.main.update", audit_target="homepageContent/main"),
    ),
    path(
        "content/settings",
        views.DocumentView.as_view(key="store_settings", audit_action="settings.store.update", audit_target="settings/store"),
    ),
    path("newsletter", views.NewsletterList.as_view()),
    path("messages", views.ContactMessageList.as_view()),
    *router.urls,
]
