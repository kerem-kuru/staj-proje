"""Geçici olarak kullanılamayan tarama okuyucusunun yerine yedeğini kullanan bileşik okuyucu.

Öğrenci taranmış belgesi için Gemini'yi seçtiğinde Gemini'nin ücretsiz katmanı sık sık kota (429),
yoğunluk (503) ya da zaman aşımı hatası verir. Belgenin kendisinde sorun olmadığı için öğrenciyi yeniden
yüklemeye zorlamak yerine belge yerelde çalışan PaddleOCR ile okunur. Okunan veriye hangi okuyucunun yerine
geçildiği ve neden yazılır (`Ek16Data.fallback_from`, `fallback_reason`); denetim raporu bunu uyarı olarak
gösterir. Yalnızca `ReaderUnavailableError` yedeğe düşürür: belge Ek-16 değilse ya da dosya bozuksa hata
olduğu gibi raporlanır.
"""
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .base import DocumentReader, ReaderUnavailableError
from .ek16 import Ek16Data

if TYPE_CHECKING:
    from documents.models import Document

logger = logging.getLogger(__name__)


class FallbackScanReader(DocumentReader):
    def __init__(self, primary: Any, fallback: Callable[[], Any]) -> None:
        """`primary` ve yedek, `read_bytes` + `read_image_bytes` sağlayan tarama okuyucularıdır. Yedek
        yalnızca gerektiğinde oluşturulur (PaddleOCR OpenCV/ONNX Runtime yükler)."""
        self._primary = primary
        self._fallback_factory = fallback
        self._fallback: Any = None

    @property
    def name(self) -> str:  # type: ignore[override]
        return self._primary.name

    @property
    def fallback(self) -> Any:
        if self._fallback is None:
            self._fallback = self._fallback_factory()
        return self._fallback

    def _extract(self, content: bytes, document: "Document") -> Ek16Data:
        return self._with_fallback("read_bytes", content, document)

    def read_image_bytes(self, image: bytes, document: "Document") -> Ek16Data:
        return self._with_fallback("read_image_bytes", image, document)

    def _with_fallback(self, method: str, content: bytes, document: "Document") -> Ek16Data:
        try:
            return getattr(self._primary, method)(content, document)
        except ReaderUnavailableError as exc:
            logger.warning("Belge #%s %s ile okunamadı (%s); %s ile okunuyor.",
                           getattr(document, "pk", None), self._primary.name, exc, self.fallback.name)
            data = getattr(self.fallback, method)(content, document)
            data.fallback_from = self._primary.name
            data.fallback_reason = str(exc)
            return data
