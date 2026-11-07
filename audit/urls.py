from django.urls import path

from audit.views import AuditLogList

urlpatterns = [path("audit-logs", AuditLogList.as_view())]
