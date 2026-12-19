"""Otomatik okuyucunun dosya türüne göre yönlendirmesi (alt okuyucular sahte)."""
from types import SimpleNamespace

import pytest

from readers.auto import AutoDocumentReader
from readers.base import DocumentReader, ReaderError, ScannedDocumentError
from readers.docx_form import EmbeddedScanFound
from readers.ek16 import Ek16Data


class Fake(DocumentReader):
    def __init__(self, name: str, error: Exception | None = None) -> None:
        self.name, self._error, self.calls = name, error, 0

    def _extract(self, content, document):
        self.calls += 1
        if self._error:
            raise self._error
        return Ek16Data(student_number="1")

    def read_image_bytes(self, image, document):
        self.calls += 1
        return Ek16Data(read_method=self.name)


def reader(pdf_error=None, word_error=None):
    pdf, word, ocr = Fake("pdf", pdf_error), Fake("docx", word_error), Fake("trocr")
    return AutoDocumentReader(pdf, word, ocr), pdf, word, ocr


def read(auto, name):
    return auto.read_bytes(b"...", SimpleNamespace(original_filename=name))


def test_text_pdf_uses_pdf_reader():
    auto, pdf, _, ocr = reader()
    assert read(auto, "ek16.pdf").read_method == "pdf"
    assert (pdf.calls, ocr.calls) == (1, 0)


def test_scanned_pdf_falls_back_to_ocr():
    auto, _, _, ocr = reader(pdf_error=ScannedDocumentError("metin yok"))
    assert read(auto, "tarama.pdf").read_method == "trocr"
    assert ocr.calls == 1


@pytest.mark.parametrize("name", ["foto.JPG", "tarama.jpeg", "ek16.png"])
def test_images_go_to_ocr(name):
    auto, *_ = reader()
    assert read(auto, name).read_method == "trocr"


def test_word_and_embedded_scan():
    auto, _, word, _ = reader()
    assert read(auto, "ek16.docx").read_method == "docx"
    auto, _, _, ocr = reader(word_error=EmbeddedScanFound(b"\x89PNG"))
    assert read(auto, "ek16.docx").read_method == "trocr"


def test_other_pdf_errors_are_not_retried_with_ocr():
    auto, _, _, ocr = reader(pdf_error=ReaderError("Ek-16 değil"))
    with pytest.raises(ReaderError, match="Ek-16 değil") as caught:
        read(auto, "baska.pdf")
    assert caught.value.reader_name == "pdf" and ocr.calls == 0
