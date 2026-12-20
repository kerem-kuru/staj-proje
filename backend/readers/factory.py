from collections.abc import Callable

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .auto import AutoDocumentReader
from .base import DocumentReader
from .docx_form import DocxFormReader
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
    """Taranmış belgeler için ayarlı okuyucu; SCAN_READER=none ise None (tarama okuma kapalı)."""
    name = name or settings.SCAN_READER
    if name == "none":
        return None
    factory = SCAN_READERS.get(name)
    if factory is None:
        raise ImproperlyConfigured(f"Bilinmeyen tarama okuyucusu: {name}")
    return factory()
