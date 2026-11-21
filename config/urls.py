from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

urlpatterns = [
    path("api/", include("core.urls")),
    path("api/auth/", include("accounts.urls_auth")),
    path("api/store/", include("store.urls")),
    path("api/admin/", include("accounts.urls_admin")),
    path("api/admin/", include("audit.urls")),
    path("api/admin/", include("uploads.urls")),
    path("api/admin/", include("catalog.urls")),
    path("api/admin/", include("orders.urls")),
    path("api/admin/", include("content.urls")),
    path("api/admin/", include("reports.urls")),
]

if settings.DEBUG:
    urlpatterns += static("/media/", document_root=settings.MEDIA_ROOT)
