"""Yönetici listesindeki filtreler, istatistikler ve Excel raporu."""
import io
from datetime import date

import pytest
from openpyxl import load_workbook
from rest_framework import status

from documents.models import Document
from documents.workflow import DocumentStatus
from students.models import StudentProfile
from validation.models import ValidationReport

URL = "/api/documents/"


def make(student: StudentProfile, state: str, reader: str = "pdf", issues=(), plan_start=None) -> Document:
    document = Document.objects.create(
        student=student, file="documents/x.pdf", original_filename=f"{student.student_number}.pdf", plan_start=plan_start
    )
    Document.objects.filter(pk=document.pk).update(status=state, extracted_data={"read_method": reader})
    ValidationReport.objects.create(
        document=document, revision=1, is_valid=not issues, summary="özet", issues=list(issues), reader_name=reader
    )
    return document


def issue(code: str, field: str, severity: str = "error") -> dict:
    return {"code": code, "field": field, "message": f"{code} mesajı", "severity": severity}


@pytest.fixture
def documents(db):
    ali = StudentProfile.objects.create(student_number="230201001", first_name="Ali", last_name="Kaya", department="Bilgisayar Mühendisliği")
    ece = StudentProfile.objects.create(student_number="230201002", first_name="Ece", last_name="Demir", department="Elektrik Mühendisliği")
    return [
        make(ali, DocumentStatus.REJECTED, "trocr", [issue("required_fields", "company_name"), issue("required_fields", "work_days")],
             plan_start=date(2027, 6, 14)),
        make(ece, DocumentStatus.APPROVED, "pdf", [issue("engineer_count", "engineer_count", "warning")], plan_start=date(2027, 7, 5)),
        make(ece, DocumentStatus.COMPLETED, "docx"),
    ]


def ids(response) -> set[int]:
    return {doc["id"] for doc in response.data["results"]}


@pytest.mark.django_db
class TestFilters:
    def test_search_by_name_or_number(self, admin_client, documents):
        assert ids(admin_client.get(URL, {"q": "kaya"})) == {documents[0].pk}
        assert ids(admin_client.get(URL, {"q": "230201002"})) == {documents[1].pk, documents[2].pk}

    def test_department_and_read_method(self, admin_client, documents):
        assert ids(admin_client.get(URL, {"department": "Elektrik Mühendisliği"})) == {documents[1].pk, documents[2].pk}
        assert ids(admin_client.get(URL, {"read_method": "trocr"})) == {documents[0].pk}

    def test_internship_start_range(self, admin_client, documents):
        assert ids(admin_client.get(URL, {"start_from": "2027-07-01"})) == {documents[1].pk}

    def test_form_status_none(self, admin_client, documents):
        assert len(ids(admin_client.get(URL, {"form_status": "YOK"}))) == 3

    def test_invalid_values_are_reported(self, admin_client, documents):
        assert admin_client.get(URL, {"read_method": "tesseract"}).status_code == status.HTTP_400_BAD_REQUEST
        assert admin_client.get(URL, {"start_from": "14.06.2027"}).status_code == status.HTTP_400_BAD_REQUEST

    def test_student_only_sees_own_even_with_filters(self, student_client, documents):
        assert ids(student_client.get(URL, {"department": "Elektrik Mühendisliği"})) == set()


@pytest.mark.django_db
class TestStatistics:
    def test_counts(self, admin_client, documents):
        data = admin_client.get(f"{URL}stats/").data

        assert data["total"] == 3
        by_status = {row["status"]: row["count"] for row in data["by_status"]}
        assert by_status["HATALI_EKSIK"] == 1 and by_status["TAMAMLANDI"] == 1
        assert data["top_issues"] == [{"code": "required_fields", "label": "Boş bırakılan zorunlu alan", "documents": 1}]
        assert {row["field"] for row in data["top_fields"]} == {"company_name", "work_days"}
        assert data["totals"] == {"errors": 2, "warnings": 1}
        assert data["ocr"]["documents"] == 1
        assert data["departments"] == ["Bilgisayar Mühendisliği", "Elektrik Mühendisliği"]

    def test_stats_follow_filters(self, admin_client, documents):
        assert admin_client.get(f"{URL}stats/", {"department": "Elektrik Mühendisliği"}).data["total"] == 2

    def test_students_cannot_see_stats(self, student_client):
        assert student_client.get(f"{URL}stats/").status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_excel_report(admin_client, documents):
    response = admin_client.get(f"{URL}report/", {"status": "HATALI_EKSIK"})

    assert response.status_code == status.HTTP_200_OK
    workbook = load_workbook(io.BytesIO(response.content))
    sheet = workbook["Başvurular"]
    assert sheet.max_row == 2  # başlık + 1 belge
    assert sheet["C2"].value == "Ali Kaya"
    assert sheet["G2"].value == "OCR (TrOCR)"
    assert sheet["H2"].value == 2
    assert "[Hata] required_fields mesajı" in sheet["N2"].value
    assert workbook["Özet"]["B1"].value == 1


@pytest.fixture
def form_records(documents):
    """Ali'nin formu bekliyor; Ece'nin tamamlanan belgesi iki kez forma gönderildi."""
    from django.utils import timezone

    from internship_forms.models import GoogleFormDelivery, GoogleFormSubmission, SubmissionStatus

    GoogleFormSubmission.objects.create(document=documents[0], form_url="https://forms.gle/a", form_title="Teslim")
    sent = GoogleFormSubmission.objects.create(
        document=documents[2], form_url="https://forms.gle/b", form_title="Teslim", status=SubmissionStatus.SENT,
        attempts=2, sent_answers={"Öğrenci Numarası": "230201002"}, sent_at=timezone.now(),
    )
    for answers in ({"Öğrenci Numarası": "23020100"}, {"Öğrenci Numarası": "230201002", "Staj Yeri": "Örnek A.Ş."}):
        GoogleFormDelivery.objects.create(
            submission=sent, form_url=sent.form_url, form_title="Teslim", answers=answers, sent_at=timezone.now()
        )
    return sent


@pytest.mark.django_db
class TestGoogleFormReport:
    def test_totals_in_stats(self, admin_client, form_records):
        forms = admin_client.get(f"{URL}stats/").data["google_forms"]
        assert forms["form_entered"] == 2 and forms["sent_documents"] == 1 and forms["deliveries"] == 2
        assert forms["last_sent_at"] is not None

    def test_list_shows_sent_data(self, admin_client, form_records):
        rows = {row["student_number"]: row for row in admin_client.get(f"{URL}google-forms/").data}
        assert set(rows) == {"230201001", "230201002"}
        assert rows["230201001"]["deliveries"] == []
        latest = rows["230201002"]["deliveries"][0]  # en yenisi önce
        assert latest["answers"] == {"Öğrenci Numarası": "230201002", "Staj Yeri": "Örnek A.Ş."}
        assert len(rows["230201002"]["deliveries"]) == 2

    def test_list_follows_filters_and_is_admin_only(self, admin_client, student_client, form_records):
        response = admin_client.get(f"{URL}google-forms/", {"department": "Bilgisayar Mühendisliği"})
        assert [row["student_number"] for row in response.data] == ["230201001"]
        assert student_client.get(f"{URL}google-forms/").status_code == status.HTTP_403_FORBIDDEN

    def test_excel_has_form_sheet_and_summary(self, admin_client, form_records):
        workbook = load_workbook(io.BytesIO(admin_client.get(f"{URL}report/").content))
        sheet = workbook["Google Form"]
        headers = [cell.value for cell in sheet[1]]
        assert headers[:9] == ["#", "Öğrenci No", "Ad Soyad", "Bölüm", "Form", "Durum", "Gönderim sayısı",
                               "Son gönderim", "Son mesaj"]
        assert headers[9:] == ["Öğrenci Numarası", "Staj Yeri"]
        rows = {row[1]: row for row in sheet.iter_rows(min_row=2, values_only=True)}
        assert rows["230201002"][6] == 2 and rows["230201002"][10] == "Örnek A.Ş."
        assert rows["230201001"][6] == 0 and rows["230201001"][7] in (None, "")
        summary = {row[0]: row[1] for row in workbook["Özet"].iter_rows(values_only=True)}
        assert summary["Forma gönderilmiş başvuru"] == 1
        assert summary["Forma gönderilen yanıt (yeniden gönderimler dahil)"] == 2
