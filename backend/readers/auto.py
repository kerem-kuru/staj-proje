"""Dosya türüne göre doğru okuyucuyu seçen bileşik okuyucu (varsayılan).

  PDF  -> metin katmanı varsa PdfFormReader; taranmışsa (metin yok) tarama okuyucusu
  DOCX -> DocxFormReader; Word içine yalnızca taranmış görüntü konmuşsa o görüntü tarama okuyucusuna gider
  DOC  -> DocxFormReader açıklayıcı hata verir (eski ikili biçim)
  JPEG / PNG -> tarama okuyucusu

Tarama okuyucusu belgede öğrencinin seçtiği okuyucudur (`Document.scan_reader`: paddleocr | gemini); seçim
yoksa SCAN_READER ayarı (paddleocr varsayılan | gemini | trocr | none) kullanılır.
Her alt okuyucu aynı `DocumentReader` arayüzünü uygular; bu sınıf yalnızca yönlendirme yapar.
"""
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .base import DocumentReader, ReaderError, ScannedDocumentError
from .docx_form import DocxFormReader, EmbeddedScanFound
from .ek16 import Ek16Data
from .pdf_form import PdfFormReader

if TYPE_CHECKING:
    from documents.models import Document

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
WORD_EXTENSIONS = {".docx", ".doc"}


class AutoDocumentReader(DocumentReader):
    name = "auto"

    def __init__(
        self,
        pdf: PdfFormReader | None = None,
        word: DocxFormReader | None = None,
        scan: Any = None,
    ) -> None:
        self._pdf = pdf or PdfFormReader()
        self._word = word or DocxFormReader()
        # read_bytes + read_image_bytes sağlayan okuyucu (PaddleOCR / Gemini / TrOCR). Verilirse her belge için
        # bu kullanılır (testler); verilmezse belgede seçilen okuyucu oluşturulur ve ada göre saklanır.
        self._fixed_scan = scan
        self._scan_readers: dict[str, Any] = {}

    def _scan(self, document: "Document") -> Any:
        """Tarama okuyucusu yalnızca taranmış belge geldiğinde oluşturulur."""
        if self._fixed_scan is not None:
            return self._fixed_scan
        from django.conf import settings

        from .factory import get_scan_reader  # döngüsel içe aktarmayı önlemek için burada

        name = getattr(document, "scan_reader", "") or settings.SCAN_READER
        if name not in self._scan_readers:
            try:
                self._scan_readers[name] = get_scan_reader(name)
            except ImportError as exc:
                raise ReaderError("Taranmış belge okuma bileşenleri sunucuda kurulu değil.") from exc
        reader = self._scan_readers[name]
        if reader is None:
            raise ReaderError(
                "Taranmış belge ve fotoğraf okuma şu anda kapalı; metin katmanlı PDF ya da Word (.docx) yükleyin."
            )
        return reader

    def _extract(self, content: bytes, document: "Document") -> Ek16Data:
        extension = Path(document.original_filename).suffix.lower()
        if extension == ".pdf":
            try:
                return self._pdf.read_bytes(content, document)
            except ScannedDocumentError:
                return self._scan(document).read_bytes(content, document)
        if extension in WORD_EXTENSIONS:
            try:
                return self._word.read_bytes(content, document)
            except EmbeddedScanFound as scan:
                return self._scan(document).read_image_bytes(scan.image, document)
        if extension in IMAGE_EXTENSIONS:
            return self._scan(document).read_bytes(content, document)
        raise ReaderError("Bu dosya türü okunamıyor.")
