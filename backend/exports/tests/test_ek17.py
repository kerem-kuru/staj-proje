import io
import zipfile
from datetime import date, datetime

import pytest
from openpyxl import load_workbook
from rest_framework import status

from documents.models import Document
from documents.services.internship_plan import HolidayCalendar
from documents.workflow import DocumentStatus
from exports.services import TEMPLATE, Ek17ExcelExporter, _line_count, absent_days, upper_tr
from students.models import StudentProfile


def make_document(profile: StudentProfile, data: dict, state: str = DocumentStatus.COMPLETED, weekdays=(0, 1, 2, 3, 4)):
    document = Document.objects.create(
        student=profile, file="documents/x.pdf", original_filename="ek16.pdf", plan_weekdays=list(weekdays)
    )
    Document.objects.filter(pk=document.pk).update(status=state, extracted_data=data)
    document.refresh_from_db()
    return document


def make_student(number: str, first: str, last: str, department: str = "Bilgisayar Mühendisliği") -> StudentProfile:
    return StudentProfile.objects.create(student_number=number, first_name=first, last_name=last, department=department)


def sheet_of(content: bytes, index: int = 0):
    return load_workbook(io.BytesIO(content)).worksheets[index]


@pytest.mark.django_db
class TestExporter:
    def test_fills_template_row(self, student_profile, valid_data):
        document = make_document(student_profile, valid_data.to_dict())

        sheet = sheet_of(Ek17ExcelExporter(today=date(2027, 5, 3)).export([document], prepared_by="Admin Kullanıcı"))

        assert sheet["B2"].value == "KOCAELİ ÜNİVERSİTESİ BİLGİSAYAR MÜHENDİSLİĞİ BÖLÜMÜ"
        assert sheet["B3"].value.startswith("2026-2027   EĞİTİM ÖĞRETİM DÖNEMİ STAJ BAŞVURU LİSTESİ")
        assert sheet["M2"].value == "MF-OGR-EK-17"  # şablonun kodu korunur
        row = [sheet[f"{col}6"].value for col in "BCDEFGHIJKLM"]
        assert row[:5] == [1, "Ayşe", "Yılmaz", "10000000146", datetime(2004, 5, 10)]
        assert row[5:9] == [2, datetime(2027, 6, 14), datetime(2027, 7, 9), 20]
        assert row[9] == "Cmt, Paz"
        assert row[10] == "H"
        assert row[11].startswith("Örnek Yazılım A.Ş. - Yeşilova Mah.")
        assert sheet["B7"].value == 2 and sheet["C7"].value is None  # boş şablon satırı
        assert sheet["C27"].value == "Tarih : 03.05.2027"
        assert sheet["C29"].value == "Adı-Soyadı: Admin Kullanıcı"

    def test_foreign_student_identity_has_nationality(self, student_profile, valid_data):
        data = valid_data.to_dict() | {"national_id": "99123456780", "nationality": "Azerbaycan"}
        sheet = sheet_of(Ek17ExcelExporter().export([make_document(student_profile, data)]))
        assert sheet["E6"].value == "99123456780\nAzerbaycan"

    def test_more_than_template_rows_inserts_rows_and_moves_footer(self, valid_data):
        documents = [make_document(make_student(f"2301{i:05d}", f"Öğrenci{i}", "Deneme"), valid_data.to_dict()) for i in range(20)]

        sheet = sheet_of(Ek17ExcelExporter(today=date(2027, 5, 3)).export(documents))

        assert [sheet[f"B{row}"].value for row in (6, 25)] == [1, 20]
        assert sheet["B26"].value.startswith("* 99 ile başlayan")
        assert "B26:J26" in {str(r) for r in sheet.merged_cells.ranges}
        assert sheet["C30"].value == "Tarih : 03.05.2027"

    def test_one_sheet_per_department(self, valid_data):
        a = make_document(make_student("1", "Ali", "Kaya", "Bilgisayar Mühendisliği"), valid_data.to_dict())
        b = make_document(make_student("2", "Can", "Er", "Elektrik Mühendisliği"), valid_data.to_dict())

        workbook = load_workbook(io.BytesIO(Ek17ExcelExporter().export([a, b])))

        assert workbook.sheetnames == ["Bilgisayar Mühendisliği", "Elektrik Mühendisliği", "Sayfa2"]
        assert workbook.worksheets[1]["B2"].value == "KOCAELİ ÜNİVERSİTESİ ELEKTRİK MÜHENDİSLİĞİ BÖLÜMÜ"
        assert workbook.worksheets[1]["C6"].value == "Can"

    def test_template_parts_are_kept_byte_for_byte(self, student_profile, valid_data):
        """Şablonun çizimi (T.C. No / Uyruğu çizgisi), zengin metinli dipnotları, yazıcı ayarları ve Sayfa2 aynen kalır."""
        content = Ek17ExcelExporter().export([make_document(student_profile, valid_data.to_dict())])

        original, produced = zipfile.ZipFile(TEMPLATE), zipfile.ZipFile(io.BytesIO(content))
        assert set(original.namelist()) == set(produced.namelist())
        for name in ("xl/drawings/drawing1.xml", "xl/sharedStrings.xml", "xl/theme/theme1.xml",
                     "xl/printerSettings/printerSettings1.bin", "xl/worksheets/sheet2.xml"):
            assert original.read(name) == produced.read(name), name
        assert load_workbook(io.BytesIO(content)).sheetnames == ["Ek17 Formu", "Sayfa2"]

    def test_cells_keep_template_borders_and_numbers_are_not_dates(self, student_profile, valid_data):
        sheet = sheet_of(Ek17ExcelExporter().export([make_document(student_profile, valid_data.to_dict())]))
        template = load_workbook(TEMPLATE).worksheets[0]

        def sides(cell):
            return tuple(getattr(cell.border, side).style for side in ("left", "right", "top", "bottom"))

        for column in "BCDEFGHIJKLM":
            assert sides(sheet[f"{column}6"]) == sides(template[f"{column}6"]), column
            assert sheet[f"{column}6"].font.name == template[f"{column}6"].font.name
        assert sheet["G6"].number_format == "General"  # şablonda G sütunu tarih biçimli: 2 -> 01.01.1900 olmasın
        assert sheet["H6"].number_format == template["H6"].number_format == "dd/mm/yyyy;@"
        assert sheet["H6"].alignment.shrink_to_fit  # dar sütunda tarih '#####' olmasın
        assert sheet["M6"].alignment.wrap_text and sheet["M6"].font.sz == 9
        assert sheet.row_dimensions[6].height > 12.6  # uzun işletme adresi için satır büyür
        assert sheet.row_dimensions[7].height == 12.6  # boş satırlar şablondaki gibi
        assert sheet.page_setup.fitToWidth == 1 and sheet.sheet_properties.pageSetUpPr.fitToPage

    def test_birth_date_and_health_status_fall_back_to_dataset(self, student_profile, valid_data):
        StudentProfile.objects.filter(pk=student_profile.pk).update(birth_date=date(2004, 5, 10), health_status=2)
        student_profile.refresh_from_db()
        data = {k: v for k, v in valid_data.to_dict().items() if k not in ("birth_date", "health_status")}

        sheet = sheet_of(Ek17ExcelExporter().export([make_document(student_profile, data)]))

        assert (sheet["F6"].value, sheet["G6"].value) == (datetime(2004, 5, 10), 2)

    def test_only_completed_documents(self, student_profile, valid_data):
        document = make_document(student_profile, valid_data.to_dict(), state=DocumentStatus.APPROVED)
        with pytest.raises(ValueError, match="Tamamlandı"):
            Ek17ExcelExporter().export([document])


def test_absent_days_lists_unselected_weekdays_and_holidays():
    document = Document(plan_weekdays=[0, 2, 4])  # pazartesi, çarşamba, cuma
    document.extracted_data = {"start_date": "2027-07-12", "end_date": "2027-07-23"}
    assert absent_days(document, HolidayCalendar()) == "Sal, Per, Cmt, Paz"

    document.plan_weekdays = [0, 1, 2, 3, 4]  # 15 Temmuz perşembe: iş gününe denk gelen tatil
    assert absent_days(document, HolidayCalendar()) == "Cmt, Paz; tatil 15.07"


def test_line_count():
    assert _line_count("", 9) == 1
    assert _line_count("Cmt, Paz", 9) == 1
    assert _line_count("Sal, Per, Cmt, Paz", 9) == 2
    assert _line_count("99123456780\nAzerbaycan", 30) == 2


def test_upper_tr():
    assert upper_tr("Bilgisayar Mühendisliği") == "BİLGİSAYAR MÜHENDİSLİĞİ"


@pytest.mark.django_db
class TestEndpoint:
    URL = "/api/exports/ek17/"

    def test_admin_downloads_xlsx(self, admin_client, student_profile, valid_data):
        document = make_document(student_profile, valid_data.to_dict())
        response = admin_client.get(self.URL, {"ids": str(document.pk)})
        assert response.status_code == status.HTTP_200_OK
        assert response["Content-Disposition"].startswith('attachment; filename="Ek-17_Bilgisayar_Muhendisligi_')
        assert sheet_of(response.content)["C6"].value == "Ayşe"

    def test_sheet_list_header(self, admin_client, valid_data):
        import json
        from urllib.parse import unquote

        make_document(make_student("1", "Ali", "Kaya", "Bilgisayar Mühendisliği"), valid_data.to_dict())
        make_document(make_student("2", "Elvin", "Mammadov", "Yazılım Mühendisliği"), valid_data.to_dict())

        response = admin_client.get(self.URL)

        assert json.loads(unquote(response["X-Ek17-Sheets"])) == [["Bilgisayar Mühendisliği", 1], ["Yazılım Mühendisliği", 1]]
        assert load_workbook(io.BytesIO(response.content)).sheetnames[:2] == ["Bilgisayar Mühendisliği", "Yazılım Mühendisliği"]

    def test_non_completed_id_is_refused(self, admin_client, student_profile, valid_data):
        document = make_document(student_profile, valid_data.to_dict(), state=DocumentStatus.APPROVED)
        response = admin_client.get(self.URL, {"ids": str(document.pk)})
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_student_forbidden(self, student_client):
        assert student_client.get(self.URL).status_code == status.HTTP_403_FORBIDDEN
