"""Django settings. All environment-specific values come from env vars (.env supported)."""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in os.getenv(name, default).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG")
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "insecure-dev-key" if DEBUG else "")
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "*" if DEBUG else "127.0.0.1,localhost")
PORT = env_int("PORT", 9000)

# ---- auth (see docs/API_CONTRACT.md) ----
JWT_SECRET = os.getenv("JWT_SECRET", "")
ACCESS_TOKEN_TTL = env_int("ACCESS_TOKEN_TTL", 900)
REFRESH_TOKEN_TTL = env_int("REFRESH_TOKEN_TTL", 604800)
COOKIE_SECURE = env_bool("COOKIE_SECURE", not DEBUG)
ALLOW_PUBLIC_REGISTRATION = env_bool("ALLOW_PUBLIC_REGISTRATION", DEBUG)
SEED_DEMO_USER = env_bool("SEED_DEMO_USER")

if not SECRET_KEY:
    raise RuntimeError("DJANGO_SECRET_KEY is required when DJANGO_DEBUG is false")
if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters")
if SEED_DEMO_USER and not DEBUG:
    raise RuntimeError("SEED_DEMO_USER must be false when DJANGO_DEBUG is false")

# ---- ChatFlow AI intake & security limits ----
CHATFLOW_RECEIVER_ALIAS = os.getenv("CHATFLOW_RECEIVER_ALIAS", "ChatFlow-LAN-Receiver")
CHATFLOW_LOCALSEND_PORT = env_int("CHATFLOW_LOCALSEND_PORT", 53317)
CHATFLOW_INBOX_DIR = Path(os.getenv("INBOX_DIR", str(BASE_DIR / "var" / "inbox")))
CHATFLOW_WORK_DIR = Path(os.getenv("WORK_DIR", str(BASE_DIR / "var" / "work")))
CHATFLOW_ARTIFACT_DIR = Path(os.getenv("ARTIFACT_DIR", str(BASE_DIR / "var" / "artifacts")))

CHATFLOW_MAX_ZIP_BYTES = env_int("MAX_ZIP_BYTES", 100 * 1024 * 1024)  # 100 MiB
CHATFLOW_MAX_UNCOMPRESSED_BYTES = env_int(
    "MAX_UNCOMPRESSED_BYTES", 500 * 1024 * 1024
)  # 500 MiB
CHATFLOW_MAX_ZIP_ENTRIES = env_int("MAX_ZIP_ENTRIES", 5000)
CHATFLOW_MAX_NESTING_DEPTH = env_int("MAX_NESTING_DEPTH", 8)
CHATFLOW_MAX_COMPRESSION_RATIO = env_int("MAX_COMPRESSION_RATIO", 100)
CHATFLOW_STABILITY_SECONDS = float(os.getenv("INBOX_STABILITY_SECONDS", "3.0"))

# ---- ChatFlow AI analysis provider (API key stays server-side only) ----
CHATFLOW_AI_PROVIDER = os.getenv("AI_PROVIDER", "local-extractive")
CHATFLOW_AI_BASE_URL = os.getenv("AI_BASE_URL", "")
CHATFLOW_AI_MODEL = os.getenv("AI_MODEL", "local-extractive-v1")
CHATFLOW_AI_API_KEY = os.getenv("AI_API_KEY", "")
CHATFLOW_AI_TIMEOUT_SECONDS = env_int("AI_TIMEOUT_SECONDS", 45)

# Allow up to MAX_ZIP_BYTES multipart uploads (with slight overhead for form fields)
DATA_UPLOAD_MAX_MEMORY_SIZE = CHATFLOW_MAX_ZIP_BYTES + 2 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "corsheaders",
    "rest_framework",
    "apps.core",
    "apps.users",
    "apps.auth",
    "apps.intake",
]

MIDDLEWARE = [
    "apps.core.middleware.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
APPEND_SLASH = False

DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=60
    )
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"

CORS_ALLOWED_ORIGINS = env_list("CORS_ORIGINS")
CORS_ALLOW_CREDENTIALS = True

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.auth.authentication.BearerAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "apps.core.exceptions.exception_handler",
}

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_FILE = os.getenv("LOG_FILE", "logs/app.log")
_handlers = {"console": {"class": "logging.StreamHandler", "formatter": "default"}}
if LOG_FILE:
    (BASE_DIR / LOG_FILE).parent.mkdir(parents=True, exist_ok=True)
    _handlers["file"] = {
        "class": "logging.handlers.RotatingFileHandler",
        "filename": str(BASE_DIR / LOG_FILE),
        "maxBytes": 10 * 1024 * 1024,
        "backupCount": 5,
        "formatter": "default",
    }
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"default": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": _handlers,
    "root": {"handlers": list(_handlers), "level": LOG_LEVEL},
}
