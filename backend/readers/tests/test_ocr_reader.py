"""OCR işlem hattı: hizalama, boş alan tespiti, satır bölütleme, onay kutusu ve kaşe tespiti.

Örnekler `fixtures/make_scans.py` ile üretilir: form el yazısı benzeri yazı tipiyle doldurulur,
döndürülür, perspektif bozulması ve gürültü eklenir. Tanıyıcı yerine kayıt tutan sahte bir sınıf
kullanılır; böylece testler model indirmeden görüntü işleme adımlarını sınar.

Gerçek TrOCR modeliyle uçtan uca test yavaştır ve model indirir; yalnızca RUN_OCR_MODEL=1
ortam değişkeniyle çalışır.
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

cv2 = pytest.importorskip("cv2")
pytest.importorskip("reportlab")

FIXTURES = Path(__file__).parent / "fixtures"
if not Path("C:/Windows/Fonts/Inkfree.ttf").exists():
    pytest.skip("El yazısı benzeri yazı tipi (Windows) bulunamadı", allow_module_level=True)
sys.path.insert(0, str(FIXTURES))

from make_samples import VALUES  # noqa: E402
from make_scans import build_scan, build_scanned_pdf  # noqa: E402

from readers.auto import AutoDocumentReader  # noqa: E402
from readers.base import ReaderError  # noqa: E402
from readers.ocr.imaging import load_page_image, split_lines  # noqa: E402
from readers.ocr.reader import OcrFormReader  # noqa: E402
from readers.ocr.recognizer import Recognition, TextRecognizer  # noqa: E402

from .pdf_builder import build_pdf  # noqa: E402


class RecordingRecognizer(TextRecognizer):
    """Kendisine kaç satır görüntüsü verildiğini kaydeder, boş metin döndürür."""

    name = "kayit"

    def __init__(self) -> None:
        self.images = []

    def recognize(self, lines):
        self.images.extend(lines)
        return [Recognition("", 0.9) for _ in lines]


def ocr_read(content: bytes, name: str, recognizer=None):
    reader = OcrFormReader(recognizer=recognizer or RecordingRecognizer())
    return reader, reader.read_bytes(content, SimpleNamespace(original_filename=name))


@pytest.fixture(scope="module")
def scan() -> bytes:
    return build_scan()


@pytest.fixture(scope="module")
def scan_result(scan):
    return ocr_read(scan, "ek16_foto.jpg")


class TestPipeline:
    def test_filled_cells_go_to_recognizer_blank_ones_do_not(self, scan_result):
        _, data = scan_result
        assert data.read_method == "trocr"
        # Fax alanı doldurulmadı: TrOCR'a hiç gönderilmemeli (güven puanı yok)
        assert "company_fax" not in data.confidence
        for field in ("student_number", "company_name", "start_date", "supervisor_phone", "student_email", "nationality"):
            assert field in data.confidence, field

    def test_multi_line_address_is_split_into_lines(self, scan_result):
        reader, _ = scan_result
        heights = [image.size[1] for image in reader.recognizer.images]
        assert len(heights) >= 27  # 26 tek satırlık hücre + 3 satırlık adres (bazıları birleşebilir)
        assert max(heights) < 80  # hiçbir görüntü birden çok satırı kapsamıyor

    def test_checkbox_stamp_and_empty_approvals(self, scan_result):
        _, data = scan_result
        assert data.health_status == 2
        assert data.has_company_stamp is True
        assert data.has_student_signature is False
        assert data.has_advisor_entry is False

    def test_missing_stamp_and_filled_student_approval(self):
        _, data = ocr_read(build_scan(stamped=False, student_approved=True, health_option=5), "ek16.jpg")
        assert data.has_company_stamp is False
        assert data.has_student_signature is True
        assert data.health_status == 5

    def test_blank_form_has_no_text(self):
        values = [{key: [] for key in section} for section in VALUES]
        reader, data = ocr_read(build_scan(values, health_option=None, stamped=False), "bos.jpg")
        assert reader.recognizer.images == []
        assert data.health_status is None and data.has_company_stamp is False

    def test_unrelated_image_is_rejected(self):
        photo = cv2.imencode(".png", (cv2.randu(cv2.UMat(900, 700, cv2.CV_8UC1), 0, 255)).get())[1].tobytes()
        with pytest.raises(ReaderError, match="Ek-16 formuyla eşleştirilemedi"):
            ocr_read(photo, "manzara.png")

    def test_scanned_pdf_falls_back_from_text_reader_to_ocr(self):
        auto = AutoDocumentReader(scan=OcrFormReader(recognizer=RecordingRecognizer()))
        data = auto.read_bytes(build_scanned_pdf(), SimpleNamespace(original_filename="tarama.pdf"))
        assert data.read_method == "trocr"
        assert data.has_company_stamp is True


def test_line_segmentation_on_synthetic_cell():
    import numpy as np

    ink = np.zeros((90, 300), np.uint8)
    ink[10:25, 20:200] = 255
    ink[40:55, 20:150] = 255
    ink[70:84, 20:100] = 255
    assert [(line.top, line.bottom) for line in split_lines(ink)] == [(10, 25), (40, 55), (70, 84)]


def test_lines_bridged_by_a_dot_are_still_split():
    """'İzmit' satırının İ noktası üstteki satıra değse bile iki satır ayrı çıkmalı."""
    import numpy as np

    ink = np.zeros((70, 300), np.uint8)
    ink[5:25, 20:250] = 255  # 1. satır
    ink[25:33, 30:33] = 255  # İ'nin noktası: iki satırın arasını dolduruyor
    ink[33:55, 20:200] = 255  # 2. satır
    lines = split_lines(ink)
    assert len(lines) == 2
    assert lines[0].top == 5 and 25 <= lines[0].bottom <= 33 and lines[1].bottom == 55


def test_single_line_with_ascenders_is_not_split():
    import numpy as np

    ink = np.zeros((40, 300), np.uint8)
    ink[5:15, 20:30] = 255  # büyük harf / üst uzantı
    ink[5:15, 120:126] = 255
    ink[15:30, 20:280] = 255  # küçük harf bölgesi
    assert len(split_lines(ink)) == 1


def test_text_pdf_page_renders():
    gray = load_page_image(build_pdf("hello"), "x.pdf")
    assert gray.ndim == 2 and gray.shape[1] > 1000


@pytest.mark.skipif(os.getenv("RUN_OCR_MODEL") != "1", reason="Gerçek TrOCR modeli: RUN_OCR_MODEL=1 ile çalıştırın")
def test_real_trocr_reads_handwriting_like_scan(scan, settings):
    from readers.ocr.recognizer import shared_trocr

    ocr = settings.OCR
    recognizer = shared_trocr(ocr["MODEL"], "cpu", ocr["NUM_BEAMS"], ocr["BATCH_SIZE"])
    _, data = ocr_read(scan, "ek16.jpg", recognizer)
    # Ölçümde (trocr-small) tarih ve sayı alanları kararlı biçimde doğru okundu; Türkçe metin alanları ve
    # bazı uzun numaralar okunamayabiliyor, bunları denetim kuralları ve güven uyarısı yakalar.
    assert data.read_method == "trocr"
    assert str(data.start_date) == "2027-06-14" and str(data.end_date) == "2027-07-09"
    assert str(data.birth_date) == "2004-05-10"
    assert (data.work_days, data.employee_count, data.engineer_count) == (20, 45, 12)
    assert data.academic_year == "2026-2027 Bahar"
    assert all(0 < score <= 1 for score in data.confidence.values())


def test_misread_email_is_reported_as_email_not_missing(scan):
    """'@' okunamasa bile e-posta alanı boş değil, okunan (hatalı) değer olarak raporlanmalı."""
    _, data = ocr_read(scan, "ek16.jpg", _SameText("aysezogrenci.edu.tr ( 4905551234567"))
    assert data.student_email == "aysezogrenci.edu.tr"
    assert data.student_phone == "+90 555 123 45 67"


class _SameText(TextRecognizer):
    """Her satır için aynı metni döndürür; testte yalnızca e-posta/telefon hücresinin sonucuna bakılır."""

    name = "iletisim"

    def __init__(self, text):
        self.text = text

    def recognize(self, lines):
        return [Recognition(self.text, 0.9) for _ in lines]


def test_specks_next_to_text_are_kept_isolated_specks_removed():
    """Küçük yazıdaki nokta ('ornek.com') ve 'i' noktası yazının yanında kalır; uzaktaki toz silinir."""
    import numpy as np

    from readers.ocr.imaging import _remove_specks

    ink = np.zeros((30, 80), np.uint8)
    ink[10:20, 10:14] = 255  # harf gövdesi
    ink[18:20, 16:18] = 255  # nokta: 2x2 piksel, harfin hemen yanında
    ink[5:7, 60:62] = 255  # toz: 2x2 piksel, yazıdan uzakta
    ink[25, 40] = 255  # tek piksel gürültü
    cleaned = _remove_specks(ink)
    assert cleaned[18:20, 16:18].all()
    assert not cleaned[5:7, 60:62].any() and cleaned[25, 40] == 0


def test_small_misalignment_is_refined_with_ecc():
    """ORB'nin birkaç piksel kaydırdığı hizalama ECC ile düzeltilir."""
    import numpy as np

    from readers.ocr.alignment import FormAligner, _printed_similarity
    from readers.ocr.template import load_template

    template = load_template()
    width, height = template.size
    shifted = np.float64([[1.0, 0.004, 3.0], [-0.003, 1.0, -2.5], [0, 0, 1]])
    misaligned = cv2.warpPerspective(template.gray, shifted, (width, height), borderValue=255)
    before = _printed_similarity(misaligned, template)
    refined = FormAligner._refine(template.gray, shifted, misaligned, template)
    assert refined is not None
    assert before < 0.95 < _printed_similarity(refined, template)


def test_poorly_aligned_form_is_rejected_instead_of_guessed(scan, monkeypatch):
    """İnce hizalamadan sonra da şablon tam oturmuyorsa kayan çizgiler 'yazı' sanılmasın: belge reddedilir."""
    from readers.ocr import alignment

    monkeypatch.setattr(alignment, "_printed_similarity", lambda aligned, template: 0.7)
    with pytest.raises(ReaderError, match="güvenilir biçimde hizalanamadı"):
        ocr_read(scan, "egik.jpg")


def test_email_cells_are_marked_for_constrained_decoding(scan):
    """Okuyucu e-posta hücrelerinin satırlarını tanıyıcıya hücre adıyla işaretler."""

    class GroupRecorder(RecordingRecognizer):
        def recognize_fields(self, lines, email_groups):
            self.groups = list(email_groups)
            return self.recognize(lines)

    recognizer = GroupRecorder()
    ocr_read(scan, "ek16.jpg", recognizer)
    marked = {group for group in recognizer.groups if group}
    assert marked == {"company_email", "supervisor_email", "_contact"}
    assert len(recognizer.groups) == len(recognizer.images)
