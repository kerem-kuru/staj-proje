"""Word (.docx) Ek-16 okuyucu: gerçek fakülte şablonu programla doldurularak sınanır."""
import io
import zipfile
from datetime import date
from types import SimpleNamespace

import pytest

from readers.base import ReaderError
from readers.docx_form import DOC_MESSAGE, DocxFormReader, EmbeddedScanFound
from validation.engine import ValidationEngine

from .docx_builder import TEMPLATE, VALUES, _png, build_docx


def read(content: bytes, name: str = "ek16.docx"):
    return DocxFormReader().read_bytes(content, SimpleNamespace(original_filename=name))


def test_blank_template_reads_empty():
    data = read(TEMPLATE.read_bytes())
    assert all(value in (None, False) for _, _, value in data.labeled_items())
    assert data.read_method == "docx"


def test_filled_template_is_read_and_passes_validation(context):
    data = read(build_docx())

    assert (data.national_id, data.nationality) == ("10000000146", "T.C.")
    assert (data.student_email, data.student_phone) == ("ayse@ogrenci.edu.tr", "+90 555 123 45 67")
    assert data.start_date == date(2027, 6, 14) and data.work_days == 20
    assert data.health_status == 2
    assert data.has_company_stamp is True
    assert data.has_student_signature is False and data.has_advisor_entry is False
    result = ValidationEngine.default().run(data, context)
    assert result.is_valid, [issue.message for issue in result.errors]


def test_missing_stamp_and_checkbox():
    data = read(build_docx(health_option=None, stamped=False))
    assert data.health_status is None
    assert data.has_company_stamp is False


def test_student_signature_detected():
    assert read(build_docx(student_signed=True)).has_student_signature is True


def test_partial_values_leave_fields_empty():
    values = {key: value for key, value in VALUES.items() if key != "company_name"}
    assert read(build_docx(values)).company_name is None


def test_old_doc_format_has_clear_message():
    with pytest.raises(ReaderError, match="Eski Word biçimi"):
        read(b"\xd0\xcf\x11\xe0", "ek16.doc")
    assert "docx" in DOC_MESSAGE


def test_word_with_only_scanned_image_goes_to_ocr():
    import docx

    document = docx.Document()
    document.add_picture(_png())
    out = io.BytesIO()
    document.save(out)
    with pytest.raises(EmbeddedScanFound) as caught:
        read(out.getvalue())
    assert caught.value.image.startswith(b"\x89PNG")


def test_other_word_document_is_not_ek16():
    import docx

    document = docx.Document()
    document.add_paragraph("Dilekçe")
    document.add_table(rows=1, cols=2)
    out = io.BytesIO()
    document.save(out)
    with pytest.raises(ReaderError, match="Ek-16 Staj Kabul Formu değil"):
        read(out.getvalue())


def test_broken_file():
    with pytest.raises(ReaderError, match="açılamadı"):
        read(zipfile.ZipFile.__name__.encode())
