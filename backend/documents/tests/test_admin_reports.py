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
