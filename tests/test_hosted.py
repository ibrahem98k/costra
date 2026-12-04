import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase


class HostedStartupTests(TestCase):
    def test_first_start_then_restart_keep_the_signing_key_and_workspace(self):
        script = """
import os
from pathlib import Path

from scripts.init_local import initialize_secret
from scripts.start_hosted import initialize_workspace

data = Path(os.environ["COSTRA_DATA_DIR"])
initialize_secret(data)
key = (data / "secret.key").read_bytes()
import django
django.setup()

from django.contrib.auth import get_user_model
from django.test import Client
from apps.catalog.models import Product
from apps.sales.models import Order

password = os.environ["COSTRA_ADMIN_PASSWORD"]
initialize_workspace()
assert get_user_model().objects.count() == 1
assert Order.objects.count() == 300
assert Product.objects.count() == 15
assert all(item.image.storage.exists(item.image.name) for item in Product.objects.all())
get_user_model().objects.filter(username="admin").update(first_name="Persistent")
initialize_secret(data)
initialize_workspace()
assert (data / "secret.key").read_bytes() == key
assert get_user_model().objects.get(username="admin").first_name == "Persistent"
assert Order.objects.count() == 300
assert "COSTRA_ADMIN_PASSWORD" not in os.environ

http = Client(HTTP_HOST="costra.example.com")
assert http.get("/healthz/").status_code == 200
assert http.get("/login/").status_code == 301
secure = Client(HTTP_HOST="costra.example.com", HTTP_X_FORWARDED_PROTO="https")
assert secure.get("/login/").status_code == 200
assert secure.login(username="admin", password=password)
assert secure.get("/products/").status_code == 200
assert Client(HTTP_HOST="unapproved.example.com", HTTP_X_FORWARDED_PROTO="https").get("/login/").status_code == 400
"""
        with TemporaryDirectory() as data:
            env = os.environ.copy()
            env.pop("COSTRA_SECRET_KEY", None)
            env.update({
                "DJANGO_SETTINGS_MODULE": "config.settings",
                "COSTRA_HOSTED": "1",
                "COSTRA_DATA_DIR": data,
                "COSTRA_PUBLIC_HOST": "costra.example.com",
                "COSTRA_ADMIN_PASSWORD": "Example-only-QA-Passphrase-921",
                "COSTRA_DEMO": "1",
            })
            run = subprocess.run(
                [sys.executable, "-c", script], env=env,
                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=90,
            )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
