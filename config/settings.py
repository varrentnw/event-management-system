"""
Django settings for the event management API.

Values that differ between machines (secrets, database credentials, debug mode)
come from environment variables, never from this file. Locally they are loaded
from a git-ignored .env file; in Docker and CI they are set by the environment.
See .env.example for the full list.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Copy variables from .env into os.environ. Variables that are already set
# (by Docker, CI or your shell) win, so .env only fills the gaps.
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    """Read an environment variable as a boolean ("1", "true", "yes" mean True)."""
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes"}


def env_list(name: str, default: str = "") -> list[str]:
    """Read a comma-separated environment variable as a list of non-empty strings."""
    return [
        item.strip()
        for item in os.environ.get(name, default).split(",")
        if item.strip()
    ]


# --- Security ---------------------------------------------------------------

# No default on purpose: a missing secret key should stop the app with a clear
# KeyError, not let it start with a guessable one.
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]

# Defaults to False, so forgetting the variable fails safe.
DEBUG = env_bool("DJANGO_DEBUG", default=False)

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", default="localhost,127.0.0.1")


# --- Applications -------------------------------------------------------------

INSTALLED_APPS = [
    # Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "django_filters",
    "accounts",
    "events",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # gunicorn serves no files, so WhiteNoise serves the static files (the
    # admin's CSS and JS) from STATIC_ROOT. Its docs place it right here.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    # After WhiteNoise, so the static files it serves don't fill the log, and
    # before the rest, so its timing and status include all of them.
    "config.middleware.RequestLogMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# --- Database -----------------------------------------------------------------
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases
# The same POSTGRES_* variables configure the database container in compose.yaml.

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["POSTGRES_DB"],
        "USER": os.environ["POSTGRES_USER"],
        "PASSWORD": os.environ["POSTGRES_PASSWORD"],
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}


# --- Cache --------------------------------------------------------------------
# DRF's rate limits count requests in Django's cache. Docker Compose sets
# REDIS_URL, so every gunicorn worker counts in the same Redis. Without it
# (tests, runserver), Django's default cache lives in each process's memory.

REDIS_URL = os.environ.get("REDIS_URL")
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        }
    }


# --- Logging --------------------------------------------------------------------
# Every line goes to standard error as key=value pairs; in Docker,
# `docker compose logs` shows it. config/middleware.py writes one line per
# request.

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "key_value": {
            "format": "time=%(asctime)s level=%(levelname)s logger=%(name)s %(message)s",
            "datefmt": "%Y-%m-%dT%H:%M:%S%z",
        },
    },
    "handlers": {
        "stderr": {"class": "logging.StreamHandler", "formatter": "key_value"},
    },
    "root": {"handlers": ["stderr"], "level": "INFO"},
    "loggers": {
        # Django's own setup prints its messages only while DEBUG is on, and
        # emails a crash's traceback to ADMINS, which is empty. Naming the
        # logger here drops those handlers, so its messages reach the root's.
        "django": {"level": "INFO"},
        # Django also logs every 4xx response, which repeats our request line.
        # Keep only its errors: a crash's traceback.
        "django.request": {"level": "ERROR"},
    },
}


# --- Authentication -----------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# --- Internationalization -----------------------------------------------------
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = "en-us"

# Datetimes are stored in UTC and converted at the edges.
TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# --- Static files ---------------------------------------------------------------
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = "static/"

# `collectstatic` copies every app's static files here, for WhiteNoise to serve.
STATIC_ROOT = BASE_DIR / "staticfiles"

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"

REST_FRAMEWORK = {
    # Who is calling: read from the "Authorization: Bearer <token>" header.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    # The fallback for any view that sets no permission_classes of its own.
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ],
    # JSON only: the browsable API can't send JWTs; Swagger UI replaces it.
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    # Lists come in pages of 20: ?page=2.
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "events.exceptions.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Rate limits: anonymous requests count per IP address, logged-in ones per
    # user. The token endpoint has its own, stricter "login" limit (see
    # accounts/views.py). Over a limit, a request gets a 429 and Retry-After.
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/minute",
        "user": "120/minute",
        "login": "5/minute",
    },
    # The client's IP address is REMOTE_ADDR: nothing sits in front of gunicorn.
    # Unset, DRF would trust the X-Forwarded-For header, which any client can
    # fake to get a fresh count with every request.
    "NUM_PROXIES": 0,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Event Management API",
    "DESCRIPTION": "Technical conferences: venues, events, tracks, sessions, "
    "speakers and attendee registration.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}
