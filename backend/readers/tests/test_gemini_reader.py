"""Gemini okuyucusu: yanıtın Ek16Data'ya çevrilmesi, hata durumları ve tarama okuyucusu seçimi.

Gerçek API'ye istek atılmaz; istemci sahtesiyle değiştirilir.
"""
import io
import json
import urllib.error
from datetime import date
from types import SimpleNamespace

import pytest
from django.core.exceptions import ImproperlyConfigured

from readers.auto import AutoDocumentReader
from readers.base import ReaderError, ScannedDocumentError
from readers.factory import get_scan_reader
from readers.gemini import FLAG_FIELDS, TEXT_FIELDS, GeminiClient, GeminiFormReader, _response_schema


class FakeClient:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result or {}, error, []

    def extract_json(self, content, mime_type):
        self.calls.append(mime_type)
        if self.error:
            raise self.error
        return self.result


def doc(name="tarama.pdf"):
    return SimpleNamespace(original_filename=name)


def gemini_answer(**overrides):
    answer = {name: "" for name in TEXT_FIELDS} | {name: False for name in FLAG_FIELDS} | {"is_ek16": True}
    answer.update(
        _identity="10000000146 / T.C.",
        student_full_name="Ayşe Yılmaz",
        student_number="220101001",
        start_date="14.06.2027",
        end_date="09.07.2027",
        work_days="20",
        is_paid="H",
        health_status="2",
        has_company_stamp=True,
    )
    answer.update(overrides)
    return answer


def test_answer_is_parsed_like_other_readers():
    client = FakeClient(gemini_answer())
    data = GeminiFormReader(client).read_bytes(b"%PDF", doc())
    assert client.calls == ["application/pdf"]
    assert data.read_method == "gemini" and data.is_ocr
    assert data.student_full_name == "Ayşe Yılmaz"
    assert (data.national_id, data.nationality) == ("10000000146", "T.C.")  # birleşik hücre PDF'teki gibi ayrılır
    assert (data.start_date, data.work_days, data.is_paid, data.health_status) == (date(2027, 6, 14), 20, False, 2)
    assert data.has_company_stamp and not data.has_student_signature and not data.has_advisor_entry
    assert data.company_name is None  # boş alan boş kalır
    assert data.confidence == {}  # Gemini güven puanı vermez; düşük güven uyarısı çıkmaz


def test_unparseable_value_goes_to_unparsed():
    data = GeminiFormReader(FakeClient(gemini_answer(work_days="yirmi"))).read_bytes(b"%PDF", doc())
    assert data.work_days is None and data.unparsed["work_days"] == "yirmi"


def test_other_document_is_rejected():
    with pytest.raises(ReaderError, match="Ek-16") as caught:
        GeminiFormReader(FakeClient({"is_ek16": False})).read_bytes(b"%PDF", doc())
    assert caught.value.reader_name == "gemini"


@pytest.mark.parametrize("name, mime", [("foto.JPG", "image/jpeg"), ("ek16.png", "image/png")])
def test_image_mime_types(name, mime):
    client = FakeClient(gemini_answer())
    GeminiFormReader(client).read_bytes(b"...", doc(name))
    assert client.calls == [mime]


def test_embedded_word_image():
    client = FakeClient(gemini_answer())
    data = GeminiFormReader(client).read_image_bytes(b"\x89PNG....", doc("ek16.docx"))
    assert client.calls == ["image/png"] and data.read_method == "gemini"
    with pytest.raises(ReaderError, match="PNG ya da JPEG"):
        GeminiFormReader(client).read_image_bytes(b"GIF89a", doc("ek16.docx"))


def test_client_error_keeps_reader_name_through_auto_reader():
    class ScannedPdf:
        def read_bytes(self, content, document):
            raise ScannedDocumentError("metin yok")

    gemini = GeminiFormReader(FakeClient(error=ReaderError("Gemini kullanım kotası doldu")))
    with pytest.raises(ReaderError, match="kota") as caught:
        AutoDocumentReader(ScannedPdf(), None, gemini).read_bytes(b"%PDF", doc())
    assert caught.value.reader_name == "gemini"


def test_missing_api_key_is_explained_without_network():
    with pytest.raises(ReaderError, match="GEMINI_API_KEY"):
        GeminiClient("", "gemini-test", 5).extract_json(b"%PDF", "application/pdf")


@pytest.mark.parametrize(
    "code, text",
    [(429, "kota"), (503, "yoğun"), (403, "anahtarı"), (404, "GEMINI_MODEL"), (400, "HTTP 400")],
)
def test_http_errors_are_explained(monkeypatch, code, text):
    def fail(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, "hata", {}, io.BytesIO(b"{}"))

    monkeypatch.setattr("urllib.request.urlopen", fail)
    with pytest.raises(ReaderError, match=text):
        GeminiClient("anahtar", "gemini-test", 5).extract_json(b"%PDF", "application/pdf")


def test_request_body_and_response_parsing(monkeypatch):
    sent = {}

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        sent["url"], sent["headers"], sent["body"] = request.full_url, dict(request.headers), json.loads(request.data)
        text = json.dumps(gemini_answer())
        return Response(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = GeminiClient("anahtar", "gemini-test", 5).extract_json(b"%PDF", "application/pdf")
    assert result["student_number"] == "220101001"
    assert sent["url"].endswith("/models/gemini-test:generateContent")
    assert sent["headers"]["X-goog-api-key"] == "anahtar"  # anahtar URL'de değil başlıkta gider
    config = sent["body"]["generationConfig"]
    assert config["temperature"] == 0 and config["responseMimeType"] == "application/json"


def test_schema_covers_every_form_field():
    properties = _response_schema()["properties"]
    assert set(properties) == {"is_ek16", *TEXT_FIELDS, *FLAG_FIELDS}


def test_scan_reader_selection(settings):
    settings.SCAN_READER = "gemini"
    assert isinstance(get_scan_reader(), GeminiFormReader)
    settings.SCAN_READER = "none"
    assert get_scan_reader() is None
    settings.SCAN_READER = "yok-boyle"
    with pytest.raises(ImproperlyConfigured):
        get_scan_reader()


def test_scan_reading_can_be_turned_off(settings):
    settings.SCAN_READER = "none"
    with pytest.raises(ReaderError, match="kapalı"):
        AutoDocumentReader().read_bytes(b"...", doc("foto.png"))


def test_trocr_is_not_used_by_default(monkeypatch):
    """TrOCR devre dışı: varsayılan ayarla taranmış belge Gemini'ye gider, TrOCR okuyucusu hiç kurulmaz."""
    from django.conf import settings as django_settings

    from readers import factory

    def trocr_must_not_run():
        raise AssertionError("TrOCR çağrılmamalıydı")

    monkeypatch.setitem(factory.SCAN_READERS, "trocr", trocr_must_not_run)
    monkeypatch.delenv("SCAN_READER", raising=False)
    assert django_settings.SCAN_READER == "gemini"
    with pytest.raises(ReaderError, match="GEMINI_API_KEY"):  # testlerde anahtar boş (conftest)
        AutoDocumentReader().read_bytes(b"...", doc("foto.png"))
