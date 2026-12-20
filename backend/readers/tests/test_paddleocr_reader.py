"""PaddleOCR (PP-OCR, ONNX Runtime) tarama okuyucusu.

PP-OCRv6 small modeli `rapidocr` paketine gömülü gelir ve bir saniyenin altında yüklenir; bu yüzden
TrOCR'ın aksine gerçek modelle yapılan testler varsayılan olarak çalışır (indirme gerekmez).
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("cv2")
pytest.importorskip("rapidocr")

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from readers.auto import AutoDocumentReader  # noqa: E402
from readers.factory import get_scan_reader  # noqa: E402
from readers.ocr.reader import PaddleOcrFormReader  # noqa: E402
from readers.ocr.recognizer import PaddleOcrRecognizer, Recognition, TextRecognizer, shared_paddleocr  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
ARIAL = Path("C:/Windows/Fonts/arial.ttf")
INK_FREE = Path("C:/Windows/Fonts/Inkfree.ttf")


def doc(name: str) -> SimpleNamespace:
    return SimpleNamespace(original_filename=name)


@pytest.fixture(scope="module")
def recognizer() -> PaddleOcrRecognizer:
    return shared_paddleocr("small", "PP-OCRv6", "tr", 8)


@pytest.fixture(scope="module")
def scan() -> bytes:
    if not INK_FREE.exists():
        pytest.skip("El yazısı benzeri yazı tipi (Windows) bulunamadı")
    sys.path.insert(0, str(FIXTURES))
    from make_scans import build_scan

    return build_scan()


def text_line(text: str) -> Image.Image:
    if not ARIAL.exists():
        pytest.skip("Arial yazı tipi bulunamadı")
    font = ImageFont.truetype(str(ARIAL), 32)
    image = Image.new("L", (24 * len(text) + 40, 56), 255)
    ImageDraw.Draw(image).text((16, 8), text, fill=0, font=font)
    return image


class _Fixed(TextRecognizer):
    name = "sabit"

    def recognize(self, lines):
        return [Recognition("", 0.9) for _ in lines]


class TestSelection:
    def test_factory_builds_paddleocr_reader(self, settings):
        settings.SCAN_READER = "paddleocr"
        reader = get_scan_reader()
        assert isinstance(reader, PaddleOcrFormReader) and reader.name == "paddleocr"

    @pytest.mark.skipif("SCAN_READER" in os.environ, reason=".env'de SCAN_READER ayarlanmış")
    def test_paddleocr_is_default_and_other_scan_readers_are_not_built(self, monkeypatch):
        from django.conf import settings as django_settings

        from readers import factory

        def must_not_run():
            raise AssertionError("Bu okuyucu kurulmamalıydı")

        monkeypatch.setitem(factory.SCAN_READERS, "gemini", must_not_run)
        monkeypatch.setitem(factory.SCAN_READERS, "trocr", must_not_run)
        assert django_settings.SCAN_READER == "paddleocr"
        assert isinstance(get_scan_reader(), PaddleOcrFormReader)

    def test_reader_uses_paddle_recognizer_by_default(self, settings):
        settings.PADDLEOCR = {**settings.PADDLEOCR, "MODEL_TYPE": "small"}
        assert isinstance(PaddleOcrFormReader().recognizer, PaddleOcrRecognizer)


class TestRecognizer:
    def test_reads_printed_turkish_line(self, recognizer):
        [result] = recognizer.recognize([text_line("Yazılım Müdürü Başiskele")])
        assert result.text == "Yazılım Müdürü Başiskele"
        assert 0.9 < result.confidence <= 1

    def test_batch_keeps_order(self, recognizer):
        texts = ["14.06.2027", "Kocaeli", "+90 555 123 45 67"]
        results = recognizer.recognize([text_line(t) for t in texts])
        assert [r.text for r in results] == texts

    def test_empty_input(self, recognizer):
        assert recognizer.recognize([]) == []


class TestPipeline:
    def test_scan_is_marked_as_paddleocr(self, scan):
        reader = PaddleOcrFormReader(recognizer=_Fixed())
        assert reader.read_bytes(scan, doc("ek16.jpg")).read_method == "paddleocr"

    def test_auto_reader_sends_image_to_paddleocr(self, scan, settings):
        settings.SCAN_READER = "paddleocr"
        auto = AutoDocumentReader(scan=PaddleOcrFormReader(recognizer=_Fixed()))
        assert auto.read_bytes(scan, doc("ek16.png")).read_method == "paddleocr"

    def test_real_model_reads_handwriting_like_scan(self, scan, recognizer):
        data = PaddleOcrFormReader(recognizer=recognizer).read_bytes(scan, doc("ek16.jpg"))
        # Ölçümde (PP-OCRv6 small) tarih, sayı ve öğretim yılı alanları doğru okundu; Türkçe karakterli
        # metin alanlarında ve e-postadaki '@' işaretinde hata olabiliyor, bunları denetim kuralları yakalar.
        assert data.read_method == "paddleocr"
        assert str(data.start_date) == "2027-06-14" and str(data.end_date) == "2027-07-09"
        assert str(data.birth_date) == "2004-05-10"
        assert (data.work_days, data.employee_count, data.engineer_count) == (20, 45, 12)
        assert data.academic_year == "2026-2027 Bahar"
        assert data.has_company_stamp and not data.has_student_signature and not data.has_advisor_entry
        assert all(0 < score <= 1 for score in data.confidence.values())
