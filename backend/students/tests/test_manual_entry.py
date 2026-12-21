"""Yöneticinin veri seti yüklemeden tek öğrenci eklemesi ve düzeltmesi."""
from datetime import date

import pytest
from rest_framework import status

from students.models import StudentProfile

URL = "/api/students/"

FULL = {
    "student_number": "990201041",
    "first_name": "Deniz",
    "last_name": "Hoca",
    "national_id": "10000000146",
    "nationality": "T.C.",
    "birth_date": "23.11.2003",
    "home_address": "Umuttepe Mah., Kocaeli Cad., No: 8, Daire: 3, İzmit/Kocaeli",
    "department": "Yazılım Mühendisliği",
    "class_year": "3",
    "submission_year": "2026-2027",
    "previous_internship_days": "20",
    "email": "deniz@ogrenci.edu.tr",
    "phone": "+90 500 000 00 06",
    "health_status": "1",
}


@pytest.mark.django_db
class TestManualStudentEntry:
    def test_admin_adds_single_student_with_dataset_conversions(self, admin_client):
        response = admin_client.post(URL, FULL, format="json")

        assert response.status_code == status.HTTP_201_CREATED, response.data
        student = StudentProfile.objects.get(student_number="990201041")
        assert student.full_name == "Deniz Hoca"
        assert student.birth_date == date(2003, 11, 23)
        assert student.previous_internship_days == 20
        assert student.health_status == 1
        assert student.home_address == FULL["home_address"]
        assert response.data["national_id"] == "10000000146"
        assert response.data["has_account"] is False

    def test_only_number_name_and_department_are_required(self, admin_client):
        data = {"student_number": "990201042", "first_name": "Ali", "last_name": "Veli", "department": "Yazılım Mühendisliği"}
        response = admin_client.post(URL, data, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        assert StudentProfile.objects.get(student_number="990201042").birth_date is None

    def test_errors_are_returned_per_field(self, admin_client):
        data = {**FULL, "first_name": " ", "birth_date": "32.13.2003", "national_id": "123",
                "email": "hoca@", "health_status": "9", "previous_internship_days": "yirmi"}
        response = admin_client.post(URL, data, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        errors = response.data["errors"]
        assert set(errors) == {"first_name", "birth_date", "national_id", "email", "health_status",
                               "previous_internship_days"}
        assert errors["birth_date"] == ["Doğum tarihi GG.AA.YYYY biçiminde bir tarih olmalı."]
        assert not StudentProfile.objects.filter(student_number="990201041").exists()

    def test_duplicate_number_is_rejected(self, admin_client):
        admin_client.post(URL, FULL, format="json")
        response = admin_client.post(URL, {**FULL, "first_name": "Başka"}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "student_number" in response.data["errors"]
        assert StudentProfile.objects.get(student_number="990201041").first_name == "Deniz"

    def test_admin_corrects_a_record(self, admin_client):
        created = admin_client.post(URL, FULL, format="json").data
        response = admin_client.patch(f"{URL}{created['id']}/", {"phone": "+90 500 000 00 07", "birth_date": "24.11.2003"},
                                      format="json")

        assert response.status_code == status.HTTP_200_OK, response.data
        student = StudentProfile.objects.get(pk=created["id"])
        assert student.phone == "+90 500 000 00 07"
        assert student.birth_date == date(2003, 11, 24)
        assert student.home_address == FULL["home_address"]  # gönderilmeyen alan korunur

    def test_correction_cannot_take_another_students_number(self, admin_client):
        first = admin_client.post(URL, FULL, format="json").data
        admin_client.post(URL, {**FULL, "student_number": "990201043"}, format="json")
        response = admin_client.patch(f"{URL}{first['id']}/", {"student_number": "990201043"}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_only_admin_can_add(self, student_client, api_client):
        assert student_client.post(URL, FULL, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert api_client.post(URL, FULL, format="json").status_code == status.HTTP_401_UNAUTHORIZED
        assert not StudentProfile.objects.filter(student_number="990201041").exists()

    def test_added_student_can_register(self, admin_client, api_client):
        admin_client.post(URL, FULL, format="json")
        response = api_client.post(
            "/api/auth/register/",
            {"email": "deniz@ogrenci.edu.tr", "password": "Guclu.Sifre123", "first_name": "Deniz",
             "last_name": "Hoca", "student_number": "990201041"},
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED, response.data
        assert StudentProfile.objects.get(student_number="990201041").user is not None
