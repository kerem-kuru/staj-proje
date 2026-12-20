"""El yazısından (TrOCR) okunan belgelere özgü denetim davranışı."""
from dataclasses import replace

from validation.types import Severity
from validation.validators import OcrConfidenceValidator, StudentIdentityValidator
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
