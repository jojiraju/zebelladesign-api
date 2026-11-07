import os
import tempfile

os.environ.setdefault("DEBUG", "1")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-not-used-anywhere-else")
os.environ.setdefault("PAYMENTS_BACKEND", "fake")
os.environ.setdefault("DATABASE_URL", "postgres://zebella:zebella@localhost:5432/zebella")

from config.settings import *  # noqa: E402,F403

MEDIA_ROOT = tempfile.mkdtemp(prefix="zebella-test-media-")
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
