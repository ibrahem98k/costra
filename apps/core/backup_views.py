from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.core.backups import BackupError, archive_path, create_backup, directory
from apps.core.backup_notices import notify_backup
from apps.reports.periods import business_today


def backups(request):
    names = sorted(
        (path.name for path in directory().glob("*.zip") if path.is_file() and not path.is_symlink()),
        reverse=True,
    )
    return render(request, "core/backups.html", {"section": "settings", "archives": names})


@require_POST
def backup_now(request):
    try:
        path, _ = create_backup()
    except (BackupError, OSError) as exc:
        messages.error(request, str(exc))
        notify_backup(f"backup-manual-error-{business_today()}", "A manual backup failed.")
    else:
        messages.success(request, f"Created {path.name}.")
        notify_backup(path.name, "A manual backup was created.")
    return redirect("backups")


def download_backup(request, name):
    try:
        path = archive_path(name)
    except BackupError as exc:
        raise Http404 from exc
    return FileResponse(path.open("rb"), as_attachment=True, filename=path.name, content_type="application/zip")
