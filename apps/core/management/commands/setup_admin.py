import os
from getpass import getpass

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.models import LoginThrottle


class Command(BaseCommand):
    help = "Create the local administrator or reset the existing administrator password."

    def add_arguments(self, parser):
        parser.add_argument("--username", default="admin")
        parser.add_argument("--reset", action="store_true")
        parser.add_argument("--from-environment", action="store_true")

    def handle(self, *args, username, reset, from_environment=False, **options):
        if from_environment and reset:
            raise CommandError("Use the interactive reset for an existing administrator.")
        User = get_user_model()
        existing = User.objects.first()
        if existing and not reset:
            self.stdout.write("The existing administrator was preserved.")
            return
        if reset and not existing:
            raise CommandError("Create the administrator before resetting the password.")
        user = existing or User(username=username, is_staff=True, is_superuser=True)
        if not existing:
            try:
                user.full_clean(exclude=["password"])
            except ValidationError as exc:
                raise CommandError(" ".join(exc.messages)) from exc
        if from_environment:
            password = os.environ.get("COSTRA_ADMIN_PASSWORD", "")
            if not password:
                raise CommandError("Set COSTRA_ADMIN_PASSWORD to create the first administrator.")
        else:
            password = getpass(f"Password for {user.get_username()}: ")
            if password != getpass("Enter the password again: "):
                raise CommandError("Passwords did not match.")
        try:
            password_validation.validate_password(password, user)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc

        with transaction.atomic():
            if User.objects.count() != int(existing is not None):
                raise CommandError("The account state changed. Run this command again.")
            user.set_password(password)
            user.save()
            LoginThrottle.objects.all().delete()
        self.stdout.write(self.style.SUCCESS("Administrator credentials saved."))
