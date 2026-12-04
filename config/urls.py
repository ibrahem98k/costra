from functools import partial

from django.contrib.auth.views import LogoutView
from django.conf import settings
from django.http import HttpResponse
from django.urls import include, path
from django.views.static import serve

from apps.core.views import WorkspaceLogin, WorkspacePasswordChange, public_error, workspace
from apps.core import backup_views, csv_import, settings_views
from django.contrib.auth.decorators import login_not_required

urlpatterns = [
    path("", workspace, name="workspace"),
    path("login/", WorkspaceLogin.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("account/password/", WorkspacePasswordChange.as_view(), name="password_change"),
    path("products/", include("apps.catalog.urls")),
    path("inventory/", include("apps.inventory.urls")),
    path("production/", include("apps.production.urls")),
    path("sales/", include("apps.sales.urls")),
    path("expenses/", include("apps.finance.urls")),
    path("reports/", include("apps.reports.urls")),
    path("settings/", settings_views.settings_home, name="settings_home"),
    path("settings/logo/", settings_views.business_logo, name="business_logo"),
    path("settings/activity/", settings_views.activity, name="activity"),
    path("settings/import/", csv_import.import_csv, name="import_csv"),
    path("settings/import/confirm/", csv_import.confirm_csv, name="confirm_csv"),
    path("settings/import/templates/<str:kind>/", csv_import.csv_template, name="csv_template"),
    path("settings/backups/", backup_views.backups, name="backups"),
    path("settings/backups/create/", backup_views.backup_now, name="backup_now"),
    path("settings/backups/download/<str:name>/", backup_views.download_backup, name="download_backup"),
    path("settings/tour/", settings_views.tour, name="onboarding"),
    path("settings/tour/<int:step>/", settings_views.tour, name="onboarding_step"),
    path("search/", settings_views.global_search, name="global_search"),
    path("notifications/", settings_views.notifications, name="notifications"),
    path("notifications/read/", settings_views.mark_notifications, name="mark_notifications"),
]

if settings.HOSTED:
    @login_not_required
    def health(request):
        return HttpResponse("ok", content_type="text/plain")

    urlpatterns.append(path("healthz/", health, name="health"))

for asset in ("brand.svg", "garment.svg", "app.css", "workspace.js", "chart.umd.js", "financial-chart.js"):
    urlpatterns.append(path(
        f"static/costra/{asset}", login_not_required(serve),
        {"path": f"costra/{asset}", "document_root": settings.STATICFILES_DIRS[0]},
    ))

handler403 = partial(public_error, status=403)
handler404 = partial(public_error, status=404)
handler500 = public_error
