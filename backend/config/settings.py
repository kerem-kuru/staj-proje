"""Proje ayarları. Ortama özgü değerler backend/.env dosyasından okunur."""
import os
from datetime import date, timedelta
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY tanımlanmalı (DEBUG kapalıyken zorunlu).")
    SECRET_KEY = "dev-yalnizca-gelistirme-anahtari"

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "accounts",
    "students",
    "documents",
    "validation",
    "readers",
    "internship_forms",
    "exports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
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

# DATABASE_URL boşsa geliştirme için SQLite kullanılır.
DATABASES = {
    "default": dj_database_url.parse(
        os.getenv("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
    )
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "tr"
TIME_ZONE = "Europe/Istanbul"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Yüklenen belgeler herkese açık servis edilmez; yetki kontrollü indirme uç noktası kullanılır.
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "accounts.authentication.VersionedJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "DEFAULT_PARSER_CLASSES": (
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "config.exceptions.json_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
}

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173")
# Ön yüz ayrı adreste çalışırsa dosya adını ve Ek-17 sayfa listesini okuyabilsin.
CORS_EXPOSE_HEADERS = ["Content-Disposition", "X-Ek17-Sheets"]

# --- Proje ayarları ---------------------------------------------------------

# auto: dosya türüne göre seçer (PDF metin katmanı / Word tablosu / taranmışsa SCAN_READER)
# pdf | docx | paddleocr | gemini | trocr: yalnızca o okuyucu | mock: yalnızca test (dosyaya bakmaz)
DOCUMENT_READER = os.getenv("DOCUMENT_READER", "auto")

# Taranmış PDF, fotoğraf ve Word içindeki taramaları okuyan yöntem:
# paddleocr (varsayılan, yerelde çalışır) | gemini (belge Google'a gönderilir) | trocr | none (tarama okunmaz)
SCAN_READER = os.getenv("SCAN_READER", "paddleocr")
# Öğrenci Gemini'yi seçtiğinde Gemini geçici olarak kullanılamazsa (kota, yoğunluk, zaman aşımı) belge bu
# okuyucuyla okunur ve raporda uyarı gösterilir. none: yedek yok, belge Hatalı/Eksik olur.
SCAN_FALLBACK_READER = os.getenv("SCAN_FALLBACK_READER", "paddleocr")

# PaddleOCR (PP-OCR) tanıma modeli; ONNX Runtime ile çalışır (RapidOCR). Yalnızca SCAN_READER=paddleocr iken.
PADDLEOCR = {
    "VERSION": os.getenv("PADDLEOCR_VERSION", "PP-OCRv6"),
    # tiny | small (pakete gömülü, indirme yok) | medium (ilk kullanımda ~77 MB indirilir; ölçümde daha doğru)
    "MODEL_TYPE": os.getenv("PADDLEOCR_MODEL_TYPE", "small"),
    # PP-OCRv6 çok dilli modeli Türkçeyi içerir
    "LANG": os.getenv("PADDLEOCR_LANG", "tr"),
    # PaddleOCR'ın güven puanları yüksek çıkar (yanlış okunan alanlarda bile 0,7-0,99); ölçümde doğru
    # okunan alanların en düşüğü 0,856 idi. Bu eşiğin altı "kontrol edin" uyarısı alır.
    "LOW_CONFIDENCE": float(os.getenv("PADDLEOCR_LOW_CONFIDENCE", "0.85")),
}

GEMINI = {
    "API_KEY": os.getenv("GEMINI_API_KEY", ""),
    "MODEL": os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
    "TIMEOUT": int(os.getenv("GEMINI_TIMEOUT", "120")),
    # Gemini 3 ve sonrası: minimal | low | medium | high; boş bırakılırsa modelin varsayılanı
    "THINKING_LEVEL": os.getenv("GEMINI_THINKING_LEVEL", "low"),
}

# background: denetim yüklemeden sonra arka plan işçisinde çalışır (OCR uzun sürebilir)
# sync: istek içinde çalışır (testler ve hata ayıklama)
DOCUMENT_PROCESSING = os.getenv("DOCUMENT_PROCESSING", "background")

# OCR hattının ortak ayarları (PaddleOCR ve TrOCR); MODEL/DEVICE/NUM_BEAMS yalnızca TrOCR içindir.
OCR = {
    # TrOCR: Hugging Face model adı ya da yerel klasör yolu
    "MODEL": os.getenv("OCR_MODEL", "microsoft/trocr-small-handwritten"),
    # auto: CUDA varsa GPU, yoksa CPU
    "DEVICE": os.getenv("OCR_DEVICE", "auto"),
    "NUM_BEAMS": int(os.getenv("OCR_NUM_BEAMS", "3")),
    "BATCH_SIZE": int(os.getenv("OCR_BATCH_SIZE", "8")),
    # TrOCR: bu güvenin altında okunan alanlar raporda "kontrol edin" uyarısı alır
    "LOW_CONFIDENCE": float(os.getenv("OCR_LOW_CONFIDENCE", "0.6")),
    # Veri setiyle karşılaştırmada OCR'ın harf hatalarına tanınan pay (0-1 benzerlik)
    "MATCH_SIMILARITY": float(os.getenv("OCR_MATCH_SIMILARITY", "0.85")),
}

GOOGLE_FORM = {
    "TIMEOUT_SECONDS": int(os.getenv("GOOGLE_FORM_TIMEOUT", "10")),
}

DOCUMENT_UPLOAD = {
    "MAX_SIZE_MB": int(os.getenv("DOCUMENT_MAX_UPLOAD_MB", "10")),
    "ALLOWED_EXTENSIONS": ["pdf", "doc", "docx", "jpg", "jpeg", "png"],
}

LOGIN_LOCK = {
    "MAX_FAILURES": int(os.getenv("LOGIN_MAX_FAILURES", "5")),
    "MINUTES": int(os.getenv("LOGIN_LOCK_MINUTES", "1")),
}

INTERNSHIP_RULES = {
    "MIN_WORK_DAYS": int(os.getenv("INTERNSHIP_MIN_WORK_DAYS", "20")),
    # Ek-16 notu: form staj başlangıcından en az 30 gün önce teslim edilir.
    "MIN_DAYS_BEFORE_START": int(os.getenv("INTERNSHIP_MIN_DAYS_BEFORE_START", "30")),
    "EXTRA_HOLIDAYS": [date.fromisoformat(d) for d in env_list("INTERNSHIP_EXTRA_HOLIDAYS")],
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
