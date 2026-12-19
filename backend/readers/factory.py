from collections.abc import Callable

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .auto import AutoDocumentReader
from .base import DocumentReader
from .docx_form import DocxFormReader
from .gemini import GeminiFormReader
from .mock import MockDocumentReader
from .pdf_form import PdfFormReader


def _ocr_reader() -> DocumentReader:
    from .ocr.reader import OcrFormReader  # OpenCV/torch gerektirir; yalnızca seçilirse yüklenir

    return OcrFormReader()


# Taranmış PDF, fotoğraf ve Word içindeki taramaları okuyan yöntemler (SCAN_READER ile seçilir).
# TrOCR şu an devre dışı (varsayılan gemini); kodu readers/ocr/ altında duruyor, SCAN_READER=trocr ile açılır.
SCAN_READERS: dict[str, Callable[[], DocumentReader]] = {
    GeminiFormReader.name: GeminiFormReader,
    "trocr": _ocr_reader,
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
    """Taranmış belgeler için ayarlı okuyucu; SCAN_READER=none ise None (tarama okuma kapalı)."""
    name = name or settings.SCAN_READER
    if name == "none":
        return None
    factory = SCAN_READERS.get(name)
    if factory is None:
        raise ImproperlyConfigured(f"Bilinmeyen tarama okuyucusu: {name}")
    return factory()
