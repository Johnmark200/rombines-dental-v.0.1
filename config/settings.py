import logging
import os
import secrets
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
import environ

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# ==============================================================================
# 1. CENTRALIZED ENVIRONMENT VARIABLE INITIALIZATION (django-environ)
# ==============================================================================
env = environ.Env(
    DJANGO_ENV=(str, 'development'),
    DJANGO_DEBUG=(bool, True),
    DJANGO_ALLOWED_HOSTS=(list, ['localhost', '127.0.0.1', '[::1]', 'rombines.test', 'testserver']),
    LANGUAGE_CODE=(str, 'en-us'),
    TIME_ZONE=(str, 'Asia/Manila'),
    SQLITE_DB_PATH=(str, 'db.sqlite3'),
    POSTGRES_DB=(str, ''),
    POSTGRES_USER=(str, 'postgres'),
    POSTGRES_PASSWORD=(str, ''),
    POSTGRES_HOST=(str, 'localhost'),
    POSTGRES_PORT=(str, '5432'),
    DB_CONN_MAX_AGE=(int, 0),
    DB_SSL_REQUIRE=(bool, False),
    DJANGO_EMAIL_BACKEND=(str, 'django.core.mail.backends.console.EmailBackend'),
    EMAIL_HOST=(str, 'smtp.gmail.com'),
    EMAIL_PORT=(int, 587),
    EMAIL_USE_TLS=(bool, True),
    EMAIL_USE_SSL=(bool, False),
    EMAIL_HOST_USER=(str, 'rombines.dental.clinic.bayawan@gmail.com'),
    EMAIL_HOST_PASSWORD=(str, ''),
    DEFAULT_FROM_EMAIL=(str, 'rombines.dental.clinic.bayawan@gmail.com'),
    SERVER_EMAIL=(str, 'rombines.dental.clinic.bayawan@gmail.com'),
    EMAIL_TIMEOUT=(int, 10),
    SEMAPHORE_API_KEY=(str, ''),
    SEMAPHORE_SENDER_NAME=(str, 'ROMBINES'),
    SEMAPHORE_API_URL=(str, 'https://semaphore.co/api/v4/messages'),
    SMS_TIMEOUT=(int, 5),
    CSRF_TRUSTED_ORIGINS=(list, ['http://localhost:8000', 'http://127.0.0.1:8000', 'http://rombines.test']),
    CORS_ALLOWED_ORIGINS=(list, ['http://localhost:8000', 'http://127.0.0.1:8000', 'http://rombines.test']),
    SESSION_COOKIE_AGE=(int, 1209600),
    SESSION_COOKIE_HTTPONLY=(bool, True),
    SESSION_COOKIE_SAMESITE=(str, 'Lax'),
    CSRF_COOKIE_HTTPONLY=(bool, False),
    CSRF_COOKIE_SAMESITE=(str, 'Lax'),
    X_FRAME_OPTIONS=(str, 'DENY'),
    STATIC_URL=(str, '/static/'),
    STATIC_ROOT=(str, 'staticfiles'),
    MEDIA_URL=(str, '/media/'),
    MEDIA_ROOT=(str, 'media'),
    MAX_AVATAR_UPLOAD_SIZE_MB=(int, 2),
    DATA_UPLOAD_MAX_MEMORY_SIZE=(int, 5242880),
    FILE_UPLOAD_MAX_MEMORY_SIZE=(int, 5242880),
    SUPERADMIN_USERNAME=(str, 'superadmin'),
    SUPERADMIN_EMAIL=(str, 'superadmin@rombines.dental'),
    SUPERADMIN_INITIAL_PASSWORD=(str, ''),
    DEFAULT_NEW_USER_PASSWORD=(str, ''),
    CLINIC_NAME=(str, 'Rombines Dental Clinic'),
    CLINIC_PHONE=(str, '09654851397'),
    CLINIC_MOBILE=(str, '09654851397'),
    CLINIC_ADDRESS=(str, 'National Highway Tinago, Bayawan City'),
    DJANGO_LOG_LEVEL=(str, 'INFO'),
)

# Load .env file from project root so changes in .env are always reflected on reload
ENV_FILE_PATH = BASE_DIR / '.env'
if ENV_FILE_PATH.exists():
    environ.Env.read_env(str(ENV_FILE_PATH), overwrite=True)

# ==============================================================================
# 2. ENVIRONMENT MODE, SECRET KEY & STARTUP VALIDATION
# ==============================================================================
DJANGO_ENV = env('DJANGO_ENV').strip().lower()
IS_PRODUCTION = DJANGO_ENV == 'production'

DEBUG = env.bool('DJANGO_DEBUG', default=not IS_PRODUCTION)

_RAW_SECRET_KEY = env.str('DJANGO_SECRET_KEY', default='').strip()

_PLACEHOLDER_SECRETS = {
    '',
    'replace-with-a-strong-50-plus-character-random-secret-key',
    'your-production-secret-key-here',
    'changeme',
    'secret',
    'dev-only-change-me',
}


def validate_environment_config(
    env_mode: str,
    debug_enabled: bool,
    secret_key: str,
    allowed_hosts: list,
    email_backend: str,
    email_host: str,
    email_user: str,
    email_password: str,
    use_tls: bool,
    use_ssl: bool,
    postgres_db: str,
    postgres_user: str,
    postgres_password: str,
    postgres_host: str,
    database_url: str = '',
) -> None:
    """
    Validates critical environment variables during Django startup.
    Prevents unsafe production startup with clear, actionable error messages
    while never printing or leaking secret values.
    """
    is_prod = env_mode == 'production'

    if use_tls and use_ssl:
        raise ImproperlyConfigured(
            "Invalid email configuration: EMAIL_USE_TLS and EMAIL_USE_SSL cannot both be True. "
            "Enable EMAIL_USE_TLS=True (typically port 587) OR EMAIL_USE_SSL=True (typically port 465)."
        )

    if is_prod and debug_enabled:
        raise ImproperlyConfigured(
            "Unsafe production configuration: DJANGO_DEBUG cannot be True when DJANGO_ENV='production'. "
            "Set DJANGO_DEBUG=False in your .env or deployment environment."
        )

    if is_prod or not debug_enabled:
        if (
            not secret_key
            or secret_key in _PLACEHOLDER_SECRETS
            or secret_key.startswith('django-insecure-')
            or len(secret_key) < 32
        ):
            raise ImproperlyConfigured(
                "Missing or insecure DJANGO_SECRET_KEY for non-debug/production environment. "
                "Set a strong random DJANGO_SECRET_KEY (at least 50 characters, not starting with "
                "'django-insecure-') in your .env file."
            )

        clean_hosts = [h.strip() for h in allowed_hosts if h and h.strip()]
        if not clean_hosts or '*' in clean_hosts:
            raise ImproperlyConfigured(
                "Unsafe DJANGO_ALLOWED_HOSTS configuration for non-debug/production environment. "
                "Provide explicit comma-separated domain names in DJANGO_ALLOWED_HOSTS and never use '*'."
            )

    if is_prod:
        if email_backend == 'django.core.mail.backends.smtp.EmailBackend':
            if not email_host or not email_user or not email_password:
                raise ImproperlyConfigured(
                    "Incomplete production SMTP configuration: EMAIL_HOST, EMAIL_HOST_USER, and "
                    "EMAIL_HOST_PASSWORD are required when using the SMTP email backend in production."
                )

        if postgres_db and not database_url:
            if not postgres_user or not postgres_password or not postgres_host:
                raise ImproperlyConfigured(
                    "Incomplete production PostgreSQL configuration: POSTGRES_USER, POSTGRES_PASSWORD, "
                    "and POSTGRES_HOST must be set when POSTGRES_DB is configured in production."
                )


# Resolve SECRET_KEY (require valid key in production/non-debug; ephemeral fallback only in local debug)
if _RAW_SECRET_KEY and _RAW_SECRET_KEY not in _PLACEHOLDER_SECRETS:
    SECRET_KEY = _RAW_SECRET_KEY
elif DEBUG and not IS_PRODUCTION:
    SECRET_KEY = secrets.token_urlsafe(50)
else:
    SECRET_KEY = _RAW_SECRET_KEY

ALLOWED_HOSTS = [h.strip() for h in env.list('DJANGO_ALLOWED_HOSTS') if h.strip()]

# ==============================================================================
# 3. APPLICATION DEFINITION & MIDDLEWARE
# ==============================================================================
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Custom Modular Apps
    'accounts.apps.AccountsConfig',
    'patients.apps.PatientsConfig',
    'appointments.apps.AppointmentsConfig',
    'dental_records.apps.DentalRecordsConfig',
    'dashboard.apps.DashboardConfig',
    'audit.apps.AuditConfig',
    'inventory.apps.InventoryConfig',
    'superadmin.apps.SuperadminConfig',
    'mobile_api.apps.MobileApiConfig',
]

MIDDLEWARE = [
    'mobile_api.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'mobile_api.middleware.BearerTokenMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            BASE_DIR / 'templates',
            BASE_DIR / 'views',
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'config.views.settings_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# ==============================================================================
# 4. DATABASE CONFIGURATION (PostgreSQL / DATABASE_URL / SQLite)
# ==============================================================================
_DATABASE_URL = env.str('DATABASE_URL', default='').strip()
_POSTGRES_DB = env.str('POSTGRES_DB', default='').strip()

if _DATABASE_URL:
    DATABASES = {
        'default': env.db('DATABASE_URL')
    }
    DATABASES['default']['CONN_MAX_AGE'] = env.int('DB_CONN_MAX_AGE', default=60 if IS_PRODUCTION else 0)
elif _POSTGRES_DB:
    _db_options = {}
    if env.bool('DB_SSL_REQUIRE', default=IS_PRODUCTION):
        _db_options['sslmode'] = 'require'
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': _POSTGRES_DB,
            'USER': env.str('POSTGRES_USER', default='postgres'),
            'PASSWORD': env.str('POSTGRES_PASSWORD', default=''),
            'HOST': env.str('POSTGRES_HOST', default='localhost'),
            'PORT': env.str('POSTGRES_PORT', default='5432'),
            'CONN_MAX_AGE': env.int('DB_CONN_MAX_AGE', default=60 if IS_PRODUCTION else 0),
            'OPTIONS': _db_options,
        }
    }
else:
    _sqlite_path = Path(env.str('SQLITE_DB_PATH', default='db.sqlite3'))
    if not _sqlite_path.is_absolute():
        _sqlite_path = BASE_DIR / _sqlite_path
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': _sqlite_path,
        }
    }

# ==============================================================================
# 5. AUTHENTICATION & PASSWORD VALIDATION
# ==============================================================================
AUTH_USER_MODEL = 'accounts.User'

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 8},
    },
]

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard_dispatch'
LOGOUT_REDIRECT_URL = 'home'

SUPERADMIN_USERNAME = env.str('SUPERADMIN_USERNAME', default='superadmin')
SUPERADMIN_EMAIL = env.str('SUPERADMIN_EMAIL', default='superadmin@rombines.dental')
SUPERADMIN_INITIAL_PASSWORD = env.str('SUPERADMIN_INITIAL_PASSWORD', default='')
DEFAULT_NEW_USER_PASSWORD = env.str('DEFAULT_NEW_USER_PASSWORD', default='')

# ==============================================================================
# 6. INTERNATIONALIZATION & LOCALIZATION
# ==============================================================================
LANGUAGE_CODE = env.str('LANGUAGE_CODE', default='en-us')
TIME_ZONE = env.str('TIME_ZONE', default='Asia/Manila')
USE_I18N = True
USE_TZ = True

# ==============================================================================
# 7. STATIC FILES & MEDIA UPLOAD CONFIGURATION
# ==============================================================================
STATIC_URL = env.str('STATIC_URL', default='/static/')
_static_root_Setting = Path(env.str('STATIC_ROOT', default='staticfiles'))
STATIC_ROOT = _static_root_Setting if _static_root_Setting.is_absolute() else (BASE_DIR / _static_root_Setting)

STATICFILES_DIRS = [
    ('css', BASE_DIR / 'css'),
    ('js', BASE_DIR / 'js'),
    ('assets', BASE_DIR / 'assets'),
    BASE_DIR / 'assets',
]

MEDIA_URL = env.str('MEDIA_URL', default='/media/')
_media_root_setting = Path(env.str('MEDIA_ROOT', default='media'))
MEDIA_ROOT = _media_root_setting if _media_root_setting.is_absolute() else (BASE_DIR / _media_root_setting)

MAX_AVATAR_UPLOAD_SIZE_MB = env.int('MAX_AVATAR_UPLOAD_SIZE_MB', default=2)
MAX_AVATAR_UPLOAD_SIZE_BYTES = MAX_AVATAR_UPLOAD_SIZE_MB * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = env.int('DATA_UPLOAD_MAX_MEMORY_SIZE', default=5242880)
FILE_UPLOAD_MAX_MEMORY_SIZE = env.int('FILE_UPLOAD_MAX_MEMORY_SIZE', default=5242880)

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ==============================================================================
# 8. CENTRALIZED SMTP & EMAIL SERVICE CONFIGURATION
# ==============================================================================
EMAIL_BACKEND = env.str(
    'EMAIL_BACKEND',
    default=env.str('DJANGO_EMAIL_BACKEND', default='django.core.mail.backends.smtp.EmailBackend')
)
EMAIL_HOST = env.str('EMAIL_HOST', default='smtp.gmail.com')
EMAIL_PORT = env.int('EMAIL_PORT', default=587)
EMAIL_USE_TLS = env.bool('EMAIL_USE_TLS', default=True)
EMAIL_USE_SSL = env.bool('EMAIL_USE_SSL', default=False)
EMAIL_HOST_USER = env.str('EMAIL_HOST_USER', default='rombines.dental.clinic.bayawan@gmail.com').strip()
_RAW_EMAIL_HOST_PASSWORD = env.str('EMAIL_HOST_PASSWORD', default='').strip()
# Google App Passwords are often copied as 4 groups of 4 chars separated by spaces;
# stripping internal spaces ensures strict RFC 4954 AUTH PLAIN/LOGIN compatibility.
EMAIL_HOST_PASSWORD = _RAW_EMAIL_HOST_PASSWORD.replace(' ', '') if EMAIL_HOST == 'smtp.gmail.com' else _RAW_EMAIL_HOST_PASSWORD
DEFAULT_FROM_EMAIL = env.str(
    'DEFAULT_FROM_EMAIL',
    default=f"Rombines Dental Clinic Notifications <{EMAIL_HOST_USER}>" if EMAIL_HOST_USER else 'rombines.dental.clinic.bayawan@gmail.com'
)
SERVER_EMAIL = env.str('SERVER_EMAIL', default='') or EMAIL_HOST_USER or DEFAULT_FROM_EMAIL
EMAIL_TIMEOUT = env.int('EMAIL_TIMEOUT', default=20)

# ==============================================================================
# 9. EXTERNAL API INTEGRATIONS (SMS GATEWAY & CLINIC METADATA)
# ==============================================================================
SEMAPHORE_API_KEY = env.str('SEMAPHORE_API_KEY', default='')
SEMAPHORE_SENDER_NAME = env.str('SEMAPHORE_SENDER_NAME', default='ROMBINES')
SEMAPHORE_API_URL = env.str('SEMAPHORE_API_URL', default='https://semaphore.co/api/v4/messages')
SMS_TIMEOUT = env.int('SMS_TIMEOUT', default=5)

CLINIC_NAME = env.str('CLINIC_NAME', default='Rombines Dental Clinic')
CLINIC_PHONE = env.str('CLINIC_PHONE', default='09654851397')
CLINIC_MOBILE = env.str('CLINIC_MOBILE', default='09654851397')
CLINIC_ADDRESS = env.str('CLINIC_ADDRESS', default='National Highway Tinago, Bayawan City')

# ==============================================================================
# 10. SECURITY, HTTPS, COOKIES, CSRF & CORS CONFIGURATION
# ==============================================================================
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env.list('CSRF_TRUSTED_ORIGINS') if o.strip()]
CORS_ALLOWED_ORIGINS = [o.strip() for o in env.list('CORS_ALLOWED_ORIGINS') if o.strip()]

SESSION_COOKIE_AGE = env.int('SESSION_COOKIE_AGE', default=1209600)
SESSION_COOKIE_HTTPONLY = env.bool('SESSION_COOKIE_HTTPONLY', default=True)
SESSION_COOKIE_SECURE = True if IS_PRODUCTION else env.bool('SESSION_COOKIE_SECURE', default=False)
SESSION_COOKIE_SAMESITE = env.str('SESSION_COOKIE_SAMESITE', default='Lax')

# CSRF_COOKIE_HTTPONLY defaults to False because frontend JS reads getCookie('csrftoken')
CSRF_COOKIE_HTTPONLY = env.bool('CSRF_COOKIE_HTTPONLY', default=False)
CSRF_COOKIE_SECURE = True if IS_PRODUCTION else env.bool('CSRF_COOKIE_SECURE', default=False)
CSRF_COOKIE_SAMESITE = env.str('CSRF_COOKIE_SAMESITE', default='Lax')

SECURE_SSL_REDIRECT = True if IS_PRODUCTION else env.bool('SECURE_SSL_REDIRECT', default=False)
SECURE_HSTS_SECONDS = (env.int('SECURE_HSTS_SECONDS', default=31536000) or 31536000) if IS_PRODUCTION else env.int('SECURE_HSTS_SECONDS', default=0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True if IS_PRODUCTION else env.bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', default=False)
SECURE_HSTS_PRELOAD = True if IS_PRODUCTION else env.bool('SECURE_HSTS_PRELOAD', default=False)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
X_FRAME_OPTIONS = env.str('X_FRAME_OPTIONS', default='DENY')

# Execute startup configuration validation
validate_environment_config(
    env_mode=DJANGO_ENV,
    debug_enabled=DEBUG,
    secret_key=SECRET_KEY,
    allowed_hosts=ALLOWED_HOSTS,
    email_backend=EMAIL_BACKEND,
    email_host=EMAIL_HOST,
    email_user=EMAIL_HOST_USER,
    email_password=EMAIL_HOST_PASSWORD,
    use_tls=EMAIL_USE_TLS,
    use_ssl=EMAIL_USE_SSL,
    postgres_db=_POSTGRES_DB,
    postgres_user=env.str('POSTGRES_USER', default=''),
    postgres_password=env.str('POSTGRES_PASSWORD', default=''),
    postgres_host=env.str('POSTGRES_HOST', default=''),
    database_url=_DATABASE_URL,
)

# ==============================================================================
# 11. LOGGING & SECRET REDACTION FILTER
# ==============================================================================
class SecretRedactionFilter(logging.Filter):
    """
    Ensures sensitive environment credentials (SECRET_KEY, SMTP passwords,
    API keys, database passwords) are never emitted in terminal or app logs.
    """

    def __init__(self, name: str = ''):
        super().__init__(name)
        raw_values = [
            SECRET_KEY,
            _RAW_EMAIL_HOST_PASSWORD,
            EMAIL_HOST_PASSWORD,
            SEMAPHORE_API_KEY,
            env.str('POSTGRES_PASSWORD', default=''),
            SUPERADMIN_INITIAL_PASSWORD,
            DEFAULT_NEW_USER_PASSWORD,
        ]
        self._sensitive_values = [val for val in raw_values if val and len(val) >= 6]

    def _redact_text(self, text: str) -> str:
        for secret in self._sensitive_values:
            if secret in text:
                text = text.replace(secret, '[REDACTED_SECRET]')
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._redact_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: self._redact_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    self._redact_text(a) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


DJANGO_LOG_LEVEL = env.str('DJANGO_LOG_LEVEL', default='INFO').upper()

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'redact_secrets': {
            '()': SecretRedactionFilter,
        },
    },
    'formatters': {
        'standard': {
            'format': '[{asctime}] {levelname} {name}: {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'filters': ['redact_secrets'],
            'formatter': 'standard',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': DJANGO_LOG_LEVEL,
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': DJANGO_LOG_LEVEL,
            'propagate': False,
        },
        'rombines': {
            'handlers': ['console'],
            'level': DJANGO_LOG_LEVEL,
            'propagate': False,
        },
    },
}
