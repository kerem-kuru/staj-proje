"""El yazısından (TrOCR) okunan belgelere özgü denetim davranışı."""
from dataclasses import replace

from readers.ek16 import Ek16Data
from validation.types import Severity
from validation.validators import (
    AddressFormatValidator,
    EmailFormatValidator,
    OcrConfidenceValidator,
    ReaderFallbackValidator,
    StudentIdentityValidator,
)
from validation.validators.student_identity import levenshtein, similarity


def test_levenshtein():
    assert levenshtein("kitten", "sitting") == 3
    assert levenshtein("", "abc") == 3
    assert levenshtein("ayse", "ayse") == 0


def test_similarity_ignores_accents():
    assert similarity("Ayşe Yılmaz", "AYSE YILMAZ") == 1.0
    assert 0.85 < similarity("Ayse Yilmas", "Ayşe Yılmaz") < 1.0


class TestIdentityTolerance:
    def test_text_layer_requires_exact_match(self, valid_data, context):
        data = replace(valid_data, student_full_name="Ayse Yilmas")
        issues = StudentIdentityValidator().validate(data, context)
        assert [i.severity for i in issues] == [Severity.ERROR]

    def test_ocr_small_letter_errors_are_tolerated_with_warning(self, valid_data, context):
        data = replace(valid_data, student_full_name="Ayse Yilmas", read_method="trocr")
        issues = StudentIdentityValidator().validate(data, context)
        assert len(issues) == 1 and issues[0].severity is Severity.WARNING
        assert "%90 benzediği için okuma hatası kabul edildi" in issues[0].message

    def test_ocr_different_name_is_still_error(self, valid_data, context):
        data = replace(valid_data, student_full_name="Mehmet Demir", read_method="trocr")
        issues = StudentIdentityValidator().validate(data, context)
        assert issues[0].severity is Severity.ERROR
        assert "El yazısından okunan değer: 'Mehmet Demir'" in issues[0].message

    def test_ocr_numbers_are_never_tolerated(self, valid_data, context):
        data = replace(valid_data, student_number="220101007", read_method="trocr")
        issues = StudentIdentityValidator().validate(data, context)
        assert [(i.field, i.severity) for i in issues] == [("student_number", Severity.ERROR)]


class TestConfidence:
    def test_low_confidence_field_is_warned(self, valid_data, context):
        data = replace(valid_data, read_method="trocr", confidence={"company_name": 0.42, "work_days": 0.97})
        issues = OcrConfidenceValidator().validate(data, context)
        assert len(issues) == 1
        assert issues[0].field == "company_name" and issues[0].severity is Severity.WARNING
        assert "%42" in issues[0].message

    def test_threshold_depends_on_read_method(self, valid_data, context):
        """PaddleOCR'ın puanları yüksek çıktığı için eşiği ayrıdır: 0,80 PaddleOCR'da uyarı, TrOCR'da değil."""
        confidence = {"company_name": 0.80, "work_days": 0.97}
        paddle = OcrConfidenceValidator().validate(replace(valid_data, read_method="paddleocr", confidence=confidence), context)
        trocr = OcrConfidenceValidator().validate(replace(valid_data, read_method="trocr", confidence=confidence), context)
        assert [i.field for i in paddle] == ["company_name"]
        assert trocr == []

    def test_not_applied_to_text_layer_documents(self, valid_data, context):
        data = replace(valid_data, read_method="pdf", confidence={"company_name": 0.1})
        assert OcrConfidenceValidator().validate(data, context) == []


def test_yes_no_value_shown_as_letter(valid_data, context):
    data = replace(valid_data, read_method="trocr", is_paid=False, confidence={"is_paid": 0.3})
    issues = OcrConfidenceValidator().validate(data, context)
    assert "'H' olarak okundu" in issues[0].message


class TestFormatAfterAcceptedMisread:
    """Kayda benzediği için okuma hatası kabul edilen değer, biçim kuralından ayrıca hata almaz."""

    def test_accepted_email_is_not_reported_as_invalid(self, valid_data, context):
        data = replace(valid_data, student_email="ayse@ogrenciedutr", read_method="paddleocr")
        identity = StudentIdentityValidator().validate(data, context)
        assert [(i.field, i.severity) for i in identity] == [("student_email", Severity.WARNING)]
        assert EmailFormatValidator("student_email").validate(data, context) == []

    def test_text_layer_email_format_is_still_checked(self, valid_data, context):
        data = replace(valid_data, student_email="ayse@ogrenciedutr")
        assert [i.field for i in EmailFormatValidator("student_email").validate(data, context)] == ["student_email"]

    def test_too_different_email_is_still_invalid(self, valid_data, context):
        data = replace(valid_data, student_email="xyzogrenci", read_method="paddleocr")
        assert [i.field for i in EmailFormatValidator("student_email").validate(data, context)] == ["student_email"]

    def test_company_email_has_no_record_so_format_is_checked(self, valid_data, context):
        data = replace(valid_data, company_email="ik@ornekcomtr", read_method="paddleocr")
        assert [i.field for i in EmailFormatValidator("company_email").validate(data, context)] == ["company_email"]

    def test_accepted_home_address_skips_address_format(self, valid_data, context, student_profile):
        address = student_profile.home_address
        misread = address.replace("Mah.", "Mah").replace("Daire", "Dalre")
        data = replace(valid_data, home_address=misread, read_method="paddleocr")
        assert AddressFormatValidator("home_address").validate(data, context) == []


class TestReaderFallbackNotice:
    def test_fallback_is_reported_as_warning(self):
        data = Ek16Data(read_method="paddleocr", fallback_from="gemini", fallback_reason="Gemini kullanım kotası doldu.")
        [issue] = ReaderFallbackValidator().validate(data, None)
        assert issue.severity == Severity.WARNING and issue.field is None
        assert "Gemini ile okunamadı (Gemini kullanım kotası doldu)" in issue.message
        assert "PaddleOCR ile okundu" in issue.message

    def test_reader_advice_is_not_repeated(self):
        reason = "Gemini şu anda yoğun ya da erişilemiyor; belgeyi birkaç dakika sonra yeniden yükleyin."
        data = Ek16Data(read_method="paddleocr", fallback_from="gemini", fallback_reason=reason)
        [issue] = ReaderFallbackValidator().validate(data, None)
        assert "(Gemini şu anda yoğun ya da erişilemiyor);" in issue.message
        assert "birkaç dakika" not in issue.message

    def test_no_notice_without_fallback(self):
        assert ReaderFallbackValidator().validate(Ek16Data(read_method="gemini"), None) == []
