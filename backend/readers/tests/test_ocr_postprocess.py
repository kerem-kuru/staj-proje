"""TrOCR çıktısını alan türüne göre düzelten kurallar (model gerektirmez)."""
import pytest

from readers.ocr.postprocess import (
    FieldPostprocessor,
    fix_numeric_tokens,
    fold,
    normalize_academic_year,
    normalize_date,
    normalize_phone,
    normalize_yes_no,
    restore_from_lexicon,
    tidy_punctuation,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1OOOOOOO146", "10000000146"), ("22O1O1OO1", "220101001"), ("2l", "21"), ("Bilgisayar", "Bilgisayar")],
)
def test_numeric_tokens(raw, expected):
    assert fix_numeric_tokens(raw, numeric_field=True) == expected


def test_numeric_field_keeps_words_without_digits():
    assert fix_numeric_tokens("1OOOOOOO146 / T.C.", numeric_field=True) == "10000000146 / T.C."


def test_mixed_field_only_touches_mostly_digit_words():
    assert fix_numeric_tokens("Teknopark 5O1 l2") == "Teknopark 501 12"
    assert fix_numeric_tokens("Bina1") == "Bina1"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("10.05.2004", "10.05.2004"), ("1O/5/2OO4", "10.05.2004"), ("10052004", "10.05.2004"), ("14 06 2027", "14.06.2027")],
)
def test_dates(raw, expected):
    assert normalize_date(raw) == expected


def test_phone_spacing_is_normalized_only_with_plus90():
    assert normalize_phone("+905551234567") == "+90 555 123 45 67"
    assert normalize_phone("+90 555 l23 45 67") == "+90 555 123 45 67"
    assert normalize_phone("0555 123 45 67") == "0555 123 45 67"  # biçim hatası gizlenmez


@pytest.mark.parametrize(("raw", "expected"), [("H", "H"), ("h.", "H"), ("E", "E"), ("Evet", "E"), ("?", "?")])
def test_yes_no(raw, expected):
    assert normalize_yes_no(raw) == expected


def test_academic_year():
    assert normalize_academic_year("2O26-2027 guz") == "2026-2027 Güz"
    assert normalize_academic_year("2026 2027 Bahar") == "2026-2027 Bahar"


def test_fold_ignores_turkish_accents_and_case():
    assert fold("ŞÜKRÜ Çağlar IŞIK") == fold("sukru caglar isik")


def test_lexicon_restores_only_accent_differences():
    assert restore_from_lexicon("Ayse Yilmaz", ["Ayşe Yılmaz"]) == "Ayşe Yılmaz"
    assert restore_from_lexicon("AYSE YILMAZ", ["Ayşe Yılmaz"]) == "Ayşe Yılmaz"
    assert restore_from_lexicon("Ayse Yilmas", ["Ayşe Yılmaz"]) == "Ayse Yilmas"  # harf farkı: dokunulmaz


def test_processor_by_field_and_contact_cell():
    processor = FieldPostprocessor({"student_full_name": ["Ayşe Yılmaz"], "student_email": ["ayse@ogrenci.edu.tr"]})
    raw = {
        "student_full_name": "Ayse Yilmaz",
        "_contact": "ayse @ ogrenci.edu.tr / +9O5551234567",
        "start_date": "14.O6.2O27",
        "is_paid": "h",
        "engineer_count": "l2",
    }
    assert processor.process(raw) == {
        "student_full_name": "Ayşe Yılmaz",
        "_contact": "ayse@ogrenci.edu.tr / +90 555 123 45 67",
        "start_date": "14.06.2027",
        "is_paid": "H",
        "engineer_count": "12",
    }


def test_contact_without_separator():
    assert FieldPostprocessor().process_field("_contact", "ayse@ogrenci.edu.tr +90 555 123 45 67") == (
        "ayse@ogrenci.edu.tr / +90 555 123 45 67"
    )


def test_plus_sign_read_as_digit_is_recovered():
    assert normalize_phone("1902621234567") == "+90 262 123 45 67"
    assert normalize_phone("4905551234567") == "+90 555 123 45 67"
    assert normalize_phone("05551234567") == "05551234567"  # 11 hane: '+90' yok, dokunulmaz
    # PaddleOCR: '+' okunmuş, ardına fazladan '1' eklenmiş
    assert normalize_phone("+190 555 123 4567") == "+90 555 123 45 67"
    assert normalize_phone("+1905551234567") == "+90 555 123 45 67"
    assert normalize_phone("+19055512345678") == "+19055512345678"  # hane sayısı tutmuyor: dokunulmaz


def test_email_dots_read_as_dashes():
    from readers.ocr.postprocess import normalize_email

    assert normalize_email("mehmet@ornek-com-tr-") == "mehmet@ornek.com.tr"
    assert normalize_email("a@my-site.com") == "a@my-site.com"


def test_yes_no_closed_set_glyphs():
    assert normalize_yes_no("#") == "H"
    assert normalize_yes_no(". He") == "H"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Yesilova Mah ... Teknopark Cad . No. 5 , Daire : 1 . Basiskele , Kocaeli",
         "Yesilova Mah. Teknopark Cad. No. 5, Daire: 1. Basiskele, Kocaeli"),
        ("Mehmet Ozturk .", "Mehmet Ozturk"),
        ("Örnek Yazılım A.Ş.", "Örnek Yazılım A.Ş."),
    ],
)
def test_tidy_punctuation(raw, expected):
    assert tidy_punctuation(raw) == expected


def test_national_id_cell_parts_cleaned_separately():
    processor = FieldPostprocessor()
    assert processor.process_field("national_id", "1OOOOOOO146 / ! T.C.") == "10000000146 / T.C."
    assert processor.process_field("national_id", "100 000 00146 / T.C.") == "10000000146 / T.C."
    assert processor.process_field("company_website", "ornek-com-tr-") == "ornek.com.tr"


def test_semester_single_letter_error():
    assert normalize_academic_year("2026-2027 GHz") == "2026-2027 Güz"
    assert normalize_academic_year("2026-2027 Bahr") == "2026-2027 Bahar"
    assert normalize_academic_year("2026-2027 xq") == "2026-2027"


def test_repeated_commas():
    assert tidy_punctuation("Yesilova Mah . , Teknopark Cad , , No. 5") == "Yesilova Mah., Teknopark Cad, No. 5"


def test_nationality_tc_tolerates_one_letter():
    processor = FieldPostprocessor()
    assert processor.process_field("national_id", "100,00000461 TLC .") == "10000000461 / T.C."
    assert processor.process_field("national_id", "99123456780 / Azerbaycan") == "99123456780 / Azerbaycan"


def test_identity_split_before_digit_fix():
    assert FieldPostprocessor().process_field("national_id", "10000000146/T.C.") == "10000000146 / T.C."
    assert FieldPostprocessor().process_field("national_id", "10000000146 ! T.C.") == "10000000146 / T.C."
