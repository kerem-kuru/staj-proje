"""Öğrenci veri setinin içe aktarılması.

`StudentDatasetImporter` satırları okuyup kaydetmeyi yönetir; dosya biçimine
özgü ayrıştırma alt sınıflara bırakılır (soyutlama). Excel desteği gerekirse
yalnızca yeni bir alt sınıf eklenir. Yöneticinin formdan tek tek girdiği öğrenci
de (`ManualStudentEntry`) aynı sütunlardan ve aynı çevirilerden geçer.
"""
import csv
import io
import re
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import IO, Any, ClassVar

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from rest_framework.exceptions import ValidationError

from readers.parsing import clean, parse_date, parse_int

from .models import StudentProfile


@dataclass
class ImportResult:
    created: int = 0
    updated: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {"created": self.created, "updated": self.updated, "errors": self.errors}


class StudentDatasetImporter(ABC):
    # Veri setindeki sütun adı -> (StudentProfile alanı, değeri çeviren fonksiyon, hata mesajındaki tür)
    COLUMNS: ClassVar[dict[str, tuple[str, Callable[[str], Any], str]]] = {
        "ogrenci_no": ("student_number", clean, "metin"),
        "ad": ("first_name", clean, "metin"),
        "soyad": ("last_name", clean, "metin"),
        "tc_kimlik_no": ("national_id", clean, "metin"),
        "uyruk": ("nationality", clean, "metin"),
        "dogum_tarihi": ("birth_date", parse_date, "GG.AA.YYYY biçiminde tarih"),
        "ikametgah_adresi": ("home_address", clean, "metin"),
        "bolum": ("department", clean, "metin"),
        "sinif": ("class_year", parse_int, "sayı"),
        "teslim_yili": ("submission_year", clean, "metin"),
        "onceki_staj_gun": ("previous_internship_days", parse_int, "sayı"),
        "eposta": ("email", clean, "metin"),
        "telefon": ("phone", clean, "metin"),
        "saglik_statusu": ("health_status", parse_int, "sayı"),
    }
    REQUIRED: ClassVar[tuple[str, ...]] = ("ogrenci_no", "ad", "soyad", "bolum")

    @abstractmethod
    def rows(self, stream: IO[bytes]) -> Iterator[dict[str, str]]:
        """Dosyadaki her satırı {sütun_adı: değer} olarak döndürür."""

    @transaction.atomic
    def import_stream(self, stream: IO[bytes]) -> ImportResult:
        result = ImportResult()
        for line_no, row in enumerate(self.rows(stream), start=2):  # 1. satır başlık
            missing = [col for col in self.REQUIRED if not row.get(col, "").strip()]
            if missing:
                result.errors.append(f"{line_no}. satır: eksik sütun(lar): {', '.join(missing)}")
                continue
            try:
                values = self._to_profile_values(row)
            except ValueError as exc:
                result.errors.append(f"{line_no}. satır: {exc}")
                continue
            number = values.pop("student_number")
            _, created = StudentProfile.objects.update_or_create(student_number=number, defaults=values)
            if created:
                result.created += 1
            else:
                result.updated += 1
        return result

    def _to_profile_values(self, row: dict[str, str]) -> dict[str, object]:
        values, errors = self._parse_columns(row)
        if errors:
            column = next(iter(errors))
            raise ValueError(f"'{column}' {self.COLUMNS[column][2]} olmalı.")
        return values

    def _parse_columns(self, row: dict[str, str]) -> tuple[dict[str, object], dict[str, str]]:
        """Her sütunu çevirir; çevrilemeyenleri {sütun: tür} olarak ayrıca döndürür."""
        values: dict[str, object] = {}
        errors: dict[str, str] = {}
        for column, (field_name, parse, kind) in self.COLUMNS.items():
            try:
                values[field_name] = parse(row.get(column) or "")
            except ValueError:
                errors[column] = kind
        return values, errors


class CsvStudentImporter(StudentDatasetImporter):
    """UTF-8 CSV okur; Excel'in Türkçe ayarındaki ';' ayırıcısını da tanır."""

    def rows(self, stream: IO[bytes]) -> Iterator[dict[str, str]]:
        text = stream.read().decode("utf-8-sig")
        try:
            dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;")
        except (csv.Error, IndexError):
            dialect = csv.excel
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
        for row in reader:
            yield {(key or "").strip().lower(): (value or "") for key, value in row.items()}


class ManualStudentEntry(StudentDatasetImporter):
    """Yöneticinin arayüzden tek tek eklediği ya da düzelttiği öğrenci.

    Veri setinde olmayan bir öğrencinin (ör. denetimde getirilen bir Ek-16'nın sahibi) baştan veri seti
    yüklemeden eklenmesi içindir. Alanlar StudentProfile adlarıyla gelir, CSV sütunlarına çevrilip içe
    aktarmayla aynı çevirilerden geçer; böylece elle girilen kayıt içe aktarılanla aynı biçimde saklanır.
    Formdan gelen değerde dosyada yapılmayan birkaç denetim daha yapılır (kimlik no, e-posta, sağlık statüsü).
    Hatalar alan adıyla döner (DRF ValidationError), arayüz ilgili alanın yanında gösterebilsin.
    """

    FIELD_TO_COLUMN: ClassVar[dict[str, str]] = {
        field_name: column for column, (field_name, _, _) in StudentDatasetImporter.COLUMNS.items()
    }
    LABELS: ClassVar[dict[str, str]] = {
        "student_number": "Öğrenci numarası",
        "first_name": "Ad",
        "last_name": "Soyad",
        "department": "Bölüm",
        "birth_date": "Doğum tarihi",
        "class_year": "Sınıf",
        "previous_internship_days": "Önceki staj gün sayısı",
        "health_status": "Sağlık yardımı statüsü",
    }
    KINDS: ClassVar[dict[str, str]] = {"GG.AA.YYYY biçiminde tarih": "GG.AA.YYYY biçiminde bir tarih", "sayı": "bir sayı"}

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    def rows(self, stream: IO[bytes] | None = None) -> Iterator[dict[str, str]]:
        yield {
            column: "" if self._data.get(field_name) is None else str(self._data.get(field_name))
            for field_name, column in self.FIELD_TO_COLUMN.items()
        }

    @transaction.atomic
    def create(self) -> StudentProfile:
        values = self._validated(instance=None)
        return StudentProfile.objects.create(**values)

    @transaction.atomic
    def update(self, profile: StudentProfile) -> StudentProfile:
        values = self._validated(instance=profile)
        for field_name, value in values.items():
            setattr(profile, field_name, value)
        profile.save()
        return profile

    def _validated(self, instance: StudentProfile | None) -> dict[str, object]:
        row = next(self.rows())
        errors: dict[str, list[str]] = {}
        for column in self.REQUIRED:
            if not row[column].strip():
                field_name = self.COLUMNS[column][0]
                errors[field_name] = [f"{self.LABELS[field_name]} boş bırakılamaz."]
        values, parse_errors = self._parse_columns(row)
        for column, kind in parse_errors.items():
            field_name = self.COLUMNS[column][0]
            errors.setdefault(field_name, []).append(
                f"{self.LABELS.get(field_name, column)} {self.KINDS.get(kind, kind)} olmalı."
            )
        self._check_extra(values, errors)
        number = values.get("student_number")
        if number and "student_number" not in errors:
            clash = StudentProfile.objects.filter(student_number=number)
            if instance is not None:
                clash = clash.exclude(pk=instance.pk)
            if clash.exists():
                errors["student_number"] = ["Bu öğrenci numarasıyla kayıtlı bir öğrenci var."]
        if errors:
            raise ValidationError(errors)
        return values

    @staticmethod
    def _check_extra(values: dict[str, object], errors: dict[str, list[str]]) -> None:
        national_id = values.get("national_id")
        if national_id and not re.fullmatch(r"\d{11}", str(national_id)):
            errors["national_id"] = ["Kimlik numarası 11 haneli olmalı (yabancı uyruklularda 99 ile başlar)."]
        email = values.get("email")
        if email:
            try:
                validate_email(email)
            except DjangoValidationError:
                errors["email"] = ["Geçerli bir e-posta adresi girin."]
        health = values.get("health_status")
        if health is not None and not 1 <= int(health) <= 6:
            errors["health_status"] = ["Sağlık yardımı statüsü 1 ile 6 arasında olmalı."]
