from __future__ import annotations

import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse_lazy

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

# The CLI/library lives in <project>/src; make it importable from Django.
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_load_env_file(BASE_DIR / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: list[str]) -> list[str]:
    value = os.environ.get(name)
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


DEBUG = _env_bool("DJANGO_DEBUG", True)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-this-key")
if not DEBUG and SECRET_KEY == "dev-only-change-this-key":
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is false")

ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", ["127.0.0.1", "localhost"])
CSRF_TRUSTED_ORIGINS = _env_list("DJANGO_CSRF_TRUSTED_ORIGINS", [])

INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "unfold.contrib.inlines",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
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
        "DIRS": [BASE_DIR / "core" / "templates"],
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
ASGI_APPLICATION = "config.asgi.application"

DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
SERVER_DATA_DIR = DATA_DIR / "servers"
SERVER_DATA_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR = BASE_DIR / "core" / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

_db_engine = os.environ.get("DISKSENTRY_DB_ENGINE", "sqlite").strip().lower()
if _db_engine in {"postgres", "postgresql"}:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("DISKSENTRY_DB_NAME", "disksentry"),
            "USER": os.environ.get("DISKSENTRY_DB_USER", "disksentry"),
            "PASSWORD": os.environ.get("DISKSENTRY_DB_PASSWORD", ""),
            "HOST": os.environ.get("DISKSENTRY_DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("DISKSENTRY_DB_PORT", "5432"),
            "CONN_MAX_AGE": int(os.environ.get("DISKSENTRY_DB_CONN_MAX_AGE", "60")),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.environ.get(
                "DISKSENTRY_DB_PATH", str(DATA_DIR / "admin.sqlite3")
            ),
            "OPTIONS": {"timeout": 30},
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [STATIC_DIR]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/admin/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/admin/login/"

UNFOLD = {
    "SITE_TITLE": "DiskSentry",
    "SITE_HEADER": "DiskSentry 管理后台",
    "SITE_SUBHEADER": "服务器磁盘监控、快照、告警与 Dry-run 策略",
    "SITE_URL": "/",
    "SITE_SYMBOL": "monitoring",
    "DASHBOARD_CALLBACK": "core.unfold_dashboard.dashboard_callback",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SHOW_BACK_BUTTON": True,
    "ENVIRONMENT": "开发环境" if DEBUG else "生产环境",
    "ENVIRONMENT_TITLE_PREFIX": "DiskSentry",
    "BORDER_RADIUS": "8px",
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": "监控",
                "separator": True,
                "items": [
                    {
                        "title": "仪表盘",
                        "icon": "dashboard",
                        "link": reverse_lazy("core:dashboard"),
                    },
                    {
                        "title": "告警",
                        "icon": "warning",
                        "link": reverse_lazy("core:alerts"),
                    },
                    {
                        "title": "清理计划",
                        "icon": "cleaning_services",
                        "link": reverse_lazy("core:plans"),
                    },
                    {
                        "title": "系统状态",
                        "icon": "monitor_heart",
                        "link": reverse_lazy("core:status"),
                    },
                ],
            },
            {
                "title": "服务器与扫描",
                "separator": True,
                "items": [
                    {
                        "title": "服务器",
                        "icon": "dns",
                        "link": reverse_lazy("admin:core_server_changelist"),
                    },
                    {
                        "title": "扫描计划",
                        "icon": "schedule",
                        "link": reverse_lazy("admin:core_scanschedule_changelist"),
                    },
                    {
                        "title": "扫描快照",
                        "icon": "folder_open",
                        "link": reverse_lazy("admin:core_scansnapshot_changelist"),
                    },
                    {
                        "title": "扫描任务",
                        "icon": "history",
                        "link": reverse_lazy("admin:core_scanjob_changelist"),
                    },
                    {
                        "title": "清理计划",
                        "icon": "cleaning_services",
                        "link": reverse_lazy("admin:core_cleanupplan_changelist"),
                    },
                ],
            },
            {
                "title": "阈值与策略",
                "separator": True,
                "items": [
                    {
                        "title": "阈值设置",
                        "icon": "tune",
                        "link": reverse_lazy("admin:core_thresholdsetting_changelist"),
                    },
                    {
                        "title": "处理策略",
                        "icon": "policy",
                        "link": reverse_lazy("admin:core_handlingpolicy_changelist"),
                    },
                ],
            },
            {
                "title": "AI 与通知",
                "separator": True,
                "items": [
                    {
                        "title": "AI 设置",
                        "icon": "smart_toy",
                        "link": reverse_lazy("admin:core_aisettings_changelist"),
                    },
                    {
                        "title": "通知设置",
                        "icon": "notifications",
                        "link": reverse_lazy("admin:core_notificationsettings_changelist"),
                    },
                ],
            },
            {
                "title": "审计与认证",
                "separator": True,
                "items": [
                    {
                        "title": "审计事件",
                        "icon": "receipt_long",
                        "link": reverse_lazy("admin:core_auditevent_changelist"),
                    },
                    {
                        "title": "用户",
                        "icon": "person",
                        "link": reverse_lazy("admin:auth_user_changelist"),
                    },
                    {
                        "title": "组",
                        "icon": "group",
                        "link": reverse_lazy("admin:auth_group_changelist"),
                    },
                ],
            },
        ],
    },
}

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False
if _env_bool("DJANGO_SECURE_COOKIES", False):
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
if _env_bool("DJANGO_BEHIND_PROXY", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = _env_bool("DJANGO_SECURE_SSL_REDIRECT", False)
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = _env_bool("DJANGO_SECURE_HSTS_PRELOAD", False)

# DiskSentry-specific settings.
DISKSENTRY_API_TOKEN = os.environ.get("DISKSENTRY_API_TOKEN", "")
DISKSENTRY_REMOTE_TIMEOUT = int(os.environ.get("DISKSENTRY_REMOTE_TIMEOUT", "180"))
DISKSENTRY_AI_TIMEOUT = int(os.environ.get("DISKSENTRY_AI_TIMEOUT", "30"))
DISKSENTRY_RULES_PATH = Path(
    os.environ.get("DISKSENTRY_RULES_PATH", str(PROJECT_ROOT / "config" / "rules.toml"))
)
DISKSENTRY_SCHEDULER_LOCK = DATA_DIR / "scheduler.lock"

DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "disksentry@localhost")
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG
    else "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = _env_bool("EMAIL_USE_SSL", False)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(DATA_DIR / "admin.log"),
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 3,
            "formatter": "standard",
        },
    },
    "root": {"handlers": ["console", "file"], "level": "INFO"},
    "loggers": {
        "django.request": {"handlers": ["console", "file"], "level": "WARNING", "propagate": False},
        "core": {"handlers": ["console", "file"], "level": "INFO", "propagate": False},
    },
}
