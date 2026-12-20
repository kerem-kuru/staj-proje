from collections.abc import Callable

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .auto import AutoDocumentReader
from .base import DocumentReader
from .docx_form import DocxFormReader
from .fallback import FallbackScanReader
from .gemini import GeminiFormReader
from .mock import MockDocumentReader
from .pdf_form import PdfFormReader


def _paddleocr_reader() -> DocumentReader:
    from .ocr.reader import PaddleOcrFormReader  # OpenCV/ONNX Runtime gerektirir; yalnızca seçilirse yüklenir

    return PaddleOcrFormReader()


def _trocr_reader() -> DocumentReader:
    from .ocr.reader import OcrFormReader  # OpenCV/torch gerektirir; yalnızca seçilirse yüklenir

    return OcrFormReader()


# Taranmış PDF, fotoğraf ve Word içindeki taramaları okuyan yöntemler (SCAN_READER ile seçilir).
# Varsayılan paddleocr (yerelde çalışır). PaddleOCR ve TrOCR aynı OCR hattını (readers/ocr/) paylaşır,
# yalnızca satır tanıyıcıları farklıdır.
SCAN_READERS: dict[str, Callable[[], DocumentReader]] = {
    "paddleocr": _paddleocr_reader,
    GeminiFormReader.name: GeminiFormReader,
    "trocr": _trocr_reader,
}

READERS: dict[str, Callable[[], DocumentReader]] = {
    AutoDocumentReader.name: AutoDocumentReader,
    PdfFormReader.name: PdfFormReader,
    DocxFormReader.name: DocxFormReader,
    **SCAN_READERS,
    MockDocumentReader.name: MockDocumentReader,
}


def get_document_reader(name: str | None = None) -> DocumentReader:
    """Ayarlardaki DOCUMENT_READER değerine göre okuyucu döndürür (varsayılan: auto)."""
    name = name or settings.DOCUMENT_READER
    factory = READERS.get(name)
    if factory is None:
        raise ImproperlyConfigured(f"Bilinmeyen belge okuyucu: {name}")
    return factory()


def get_scan_reader(name: str | None = None) -> DocumentReader | None:
    """Taranmış belgeler için okuyucu: öğrencinin seçtiği ya da ayarlı (SCAN_READER) okuyucu.

    SCAN_READER=none ise None (tarama okuma kapalı). Seçilen okuyucu dış bir servisse (Gemini) ve
    SCAN_FALLBACK_READER tanımlıysa, servis geçici olarak kullanılamadığında yedeğe geçen okuyucu döner.
    """
    name = name or settings.SCAN_READER
    if name == "none":
        return None
    factory = SCAN_READERS.get(name)
    if factory is None:
        raise ImproperlyConfigured(f"Bilinmeyen tarama okuyucusu: {name}")
    fallback = settings.SCAN_FALLBACK_READER
    if name in EXTERNAL_SCAN_READERS and fallback not in ("", "none", name):
        if fallback not in SCAN_READERS:
            raise ImproperlyConfigured(f"Bilinmeyen yedek tarama okuyucusu: {fallback}")
        return FallbackScanReader(factory(), SCAN_READERS[fallback])
    return factory()


# Belgeyi kurum dışına (Google) gönderen okuyucular: öğrencinin açık onayı gerekir (KVKK)
EXTERNAL_SCAN_READERS = frozenset({GeminiFormReader.name})

# Öğrencinin yükleme ekranında seçebileceği tarama okuyucuları (TrOCR yalnızca ayarla seçilebilir)
SCAN_READER_LABELS = {
    "paddleocr": "PaddleOCR (sunucuda okunur)",
    GeminiFormReader.name: "Gemini (Google'a gönderilir; el yazısında daha doğru)",
}


def selectable_scan_readers() -> list[dict[str, object]]:
    """Yükleme ekranında sunulacak seçenekler. Gemini yalnızca API anahtarı tanımlıysa sunulur."""
    options = []
    for name, label in SCAN_READER_LABELS.items():
        if name == GeminiFormReader.name and not settings.GEMINI["API_KEY"]:
            continue
        options.append({
            "name": name,
            "label": label,
            "external": name in EXTERNAL_SCAN_READERS,
            "default": name == settings.SCAN_READER,
        })
    return options
