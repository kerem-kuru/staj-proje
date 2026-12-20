"""Okuyucu seçimi ve yedeğe geçme: öğrenci Gemini'yi seçtiğinde Gemini geçici olarak kullanılamıyorsa
(kota, yoğunluk, zaman aşımı, bağlantı) belge PaddleOCR ile okunur. Gerçek API'ye istek atılmaz."""
import io
import socket
import urllib.error
from types import SimpleNamespace

import pytest

from readers import factory
from readers.auto import AutoDocumentReader
from readers.base import ReaderError, ReaderUnavailableError
from readers.ek16 import Ek16Data
from readers.fallback import FallbackScanReader
from readers.gemini import GeminiClient, GeminiFormReader


def doc(name="foto.jpg", scan_reader=""):
    return SimpleNamespace(pk=1, original_filename=name, scan_reader=scan_reader)


class FakeScan:
    """read_bytes / read_image_bytes sağlayan sahte tarama okuyucusu."""

    def __init__(self, name, error=None):
        self.name, self.error, self.calls = name, error, []

    def _read(self, method):
        self.calls.append(method)
        if self.error:
            raise self.error
        return Ek16Data(student_full_name="Ayşe Yılmaz", read_method=self.name)

    def read_bytes(self, content, document):
        return self._read("read_bytes")

    def read_image_bytes(self, image, document):
        return self._read("read_image_bytes")


class TestFallbackScanReader:
    def test_unavailable_primary_falls_back_and_says_why(self):
        gemini = FakeScan("gemini", ReaderUnavailableError("Gemini kullanım kotası doldu."))
        paddle = FakeScan("paddleocr")
        data = FallbackScanReader(gemini, lambda: paddle).read_bytes(b"...", doc())
        assert paddle.calls == ["read_bytes"]
        assert data.read_method == "paddleocr"
        assert (data.fallback_from, data.fallback_reason) == ("gemini", "Gemini kullanım kotası doldu.")

    def test_word_embedded_scan_falls_back_too(self):
        gemini = FakeScan("gemini", ReaderUnavailableError("yoğun"))
        paddle = FakeScan("paddleocr")
        data = FallbackScanReader(gemini, lambda: paddle).read_image_bytes(b"...", doc("ek16.docx"))
        assert paddle.calls == ["read_image_bytes"] and data.fallback_from == "gemini"

    def test_document_problems_are_not_hidden_by_fallback(self):
        """Belge Ek-16 değilse yedeğe geçilmez; hata Gemini'nin adıyla raporlanır."""
        built = []
        gemini = FakeScan("gemini", ReaderError("Yüklenen belge Ek-16 Staj Kabul Formu olarak tanınmadı."))
        reader = FallbackScanReader(gemini, lambda: built.append(1))
        with pytest.raises(ReaderError, match="Ek-16") as caught:
            reader.read_bytes(b"...", doc())
        assert caught.value.reader_name == "gemini" and built == []  # yedek hiç oluşturulmadı

    def test_success_needs_no_fallback(self):
        data = FallbackScanReader(FakeScan("gemini"), lambda: pytest.fail("yedek kurulmamalı")).read_bytes(b"", doc())
        assert data.read_method == "gemini" and data.fallback_from is None


class TestGeminiErrorKinds:
    @pytest.mark.parametrize("code", [429, 500, 502, 503, 504])
    def test_quota_and_server_errors_are_temporary(self, monkeypatch, code):
        def fail(request, timeout):
            raise urllib.error.HTTPError(request.full_url, code, "hata", {}, io.BytesIO(b"{}"))

        monkeypatch.setattr("urllib.request.urlopen", fail)
        with pytest.raises(ReaderUnavailableError):
            GeminiClient("anahtar", "gemini-test", 5).extract_json(b"%PDF", "application/pdf")

    @pytest.mark.parametrize("code", [400, 401, 403, 404])
    def test_configuration_errors_are_not_temporary(self, monkeypatch, code):
        def fail(request, timeout):
            raise urllib.error.HTTPError(request.full_url, code, "hata", {}, io.BytesIO(b"{}"))

        monkeypatch.setattr("urllib.request.urlopen", fail)
        with pytest.raises(ReaderError) as caught:
            GeminiClient("anahtar", "gemini-test", 5).extract_json(b"%PDF", "application/pdf")
        assert not isinstance(caught.value, ReaderUnavailableError)

    @pytest.mark.parametrize(
        "error", [socket.timeout(), TimeoutError(), urllib.error.URLError(socket.timeout()), urllib.error.URLError("dns")]
    )
    def test_timeouts_and_network_errors_are_temporary(self, monkeypatch, error):
        def fail(request, timeout):
            raise error

        monkeypatch.setattr("urllib.request.urlopen", fail)
        with pytest.raises(ReaderUnavailableError):
            GeminiClient("anahtar", "gemini-test", 5).extract_json(b"%PDF", "application/pdf")

    def test_missing_key_is_temporary(self):
        with pytest.raises(ReaderUnavailableError):
            GeminiClient("", "gemini-test", 5).extract_json(b"%PDF", "application/pdf")


class TestSelection:
    def test_gemini_gets_paddleocr_fallback_by_default(self, settings):
        settings.SCAN_FALLBACK_READER = "paddleocr"
        reader = factory.get_scan_reader("gemini")
        assert isinstance(reader, FallbackScanReader) and reader.name == "gemini"

    def test_local_reader_has_no_fallback(self, settings, monkeypatch):
        monkeypatch.setitem(factory.SCAN_READERS, "paddleocr", lambda: FakeScan("paddleocr"))
        assert isinstance(factory.get_scan_reader("paddleocr"), FakeScan)

    def test_gemini_offered_only_with_api_key(self, settings):
        settings.GEMINI = {**settings.GEMINI, "API_KEY": ""}
        assert [o["name"] for o in factory.selectable_scan_readers()] == ["paddleocr"]
        settings.GEMINI = {**settings.GEMINI, "API_KEY": "anahtar"}
        options = {o["name"]: o for o in factory.selectable_scan_readers()}
        assert set(options) == {"paddleocr", "gemini"}
        assert options["gemini"]["external"] and not options["paddleocr"]["external"]

    def test_auto_reader_uses_the_documents_choice(self, settings, monkeypatch):
        settings.SCAN_READER = "paddleocr"
        built = {"paddleocr": FakeScan("paddleocr"), "gemini": FakeScan("gemini")}
        monkeypatch.setattr(factory, "get_scan_reader", lambda name=None: built[name])
        reader = AutoDocumentReader()
        assert reader.read_bytes(b"...", doc(scan_reader="gemini")).read_method == "gemini"
        assert reader.read_bytes(b"...", doc(scan_reader="")).read_method == "paddleocr"  # seçim yoksa ayar
        assert built["gemini"].calls == ["read_bytes"] and built["paddleocr"].calls == ["read_bytes"]

    def test_gemini_reader_through_fallback_end_to_end(self, settings, monkeypatch):
        """Gerçek GeminiFormReader + sahte istemci 503 verir -> PaddleOCR yerine geçen sahte okuyucu okur."""
        settings.SCAN_FALLBACK_READER = "paddleocr"

        class Busy:
            def extract_json(self, content, mime_type):
                raise ReaderUnavailableError("Gemini şu anda yoğun ya da erişilemiyor.")

        monkeypatch.setitem(factory.SCAN_READERS, "gemini", lambda: GeminiFormReader(Busy()))
        monkeypatch.setitem(factory.SCAN_READERS, "paddleocr", lambda: FakeScan("paddleocr"))
        data = AutoDocumentReader().read_bytes(b"...", doc(scan_reader="gemini"))
        assert (data.read_method, data.fallback_from) == ("paddleocr", "gemini")
