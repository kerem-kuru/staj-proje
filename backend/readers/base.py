"""Belge okuyucu soyutlaması.

Sistemin geri kalanı yalnızca `DocumentReader.read()` ile konuşur; belgenin metin katmanlı
PDF'ten mi, Word tablosundan mı, yoksa OCR ile el yazısından mı okunduğunu bilmez.
Yeni bir okuma yöntemi eklemek = yeni bir alt sınıf + factory kaydı.
"""
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar

from .ek16 import Ek16Data

if TYPE_CHECKING:
    from documents.models import Document


class ReaderError(Exception):
    """Belge okunamadığında fırlatılır; mesajı kullanıcıya gösterilir."""

    def __init__(self, message: str, reader_name: str | None = None) -> None:
        super().__init__(message)
        self.reader_name = reader_name


class ReaderUnavailableError(ReaderError):
    """Okuma servisi geçici olarak kullanılamıyor (kota, yoğunluk, zaman aşımı, bağlantı ya da eksik anahtar).

    Belgenin kendisinde sorun yoktur; başka bir okuyucuyla okunabilir (bkz. `fallback.FallbackScanReader`).
    """


class ScannedDocumentError(ReaderError):
    """Belgede metin katmanı yok (taranmış PDF); içerik ancak OCR ile okunabilir."""


class DocumentReader(ABC):
    name: ClassVar[str]

    def read(self, document: "Document") -> Ek16Data:
        """Şablon metot: dosyayı açar, okumayı alt sınıfa bırakır, okuma yöntemini işaretler."""
        if not document.file:
            raise ReaderError("Belgeye ait dosya bulunamadı.", self.name)
        try:
            with document.file.open("rb") as stream:
                content = stream.read()
        except OSError as exc:
            raise ReaderError("Belge dosyası açılamadı.", self.name) from exc
        return self.read_bytes(content, document)

    def read_bytes(self, content: bytes, document: "Document") -> Ek16Data:
        try:
            data = self._extract(content, document)
        except ReaderError as exc:
            exc.reader_name = exc.reader_name or self.name
            raise
        data.read_method = data.read_method or self.name
        return data

    @abstractmethod
    def _extract(self, content: bytes, document: "Document") -> Ek16Data:
        """Dosya içeriğinden Ek-16 alanlarını çıkarır."""
