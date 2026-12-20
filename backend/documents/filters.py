"""Belge listesinin sorgu parametreleriyle filtrelenmesi.

Liste, istatistik ve Excel raporu aynı filtreyi kullanır; böylece yöneticinin ekranda
gördüğü liste ile indirdiği rapor her zaman aynı belgeleri kapsar.

Parametreler: status, exclude_status, q (öğrenci no/ad/soyad/dosya adı), department,
read_method (pdf/docx/paddleocr/gemini/trocr), uploaded_from/uploaded_to (YYYY-AA-GG), start_from/start_to
(öğrencinin seçtiği staj başlangıcı), form_status (Google Form gönderim durumu), ordering.
"""
from datetime import date

from django.db.models import Q, QuerySet
from rest_framework.exceptions import ValidationError

from internship_forms.models import SubmissionStatus

from .models import Document
from .workflow import DocumentStatus

ORDERINGS = {
    "yeni": "-created_at",
    "eski": "created_at",
    "guncel": "-updated_at",
    "ogrenci": "student__student_number",
    "staj": "plan_start",
}
READ_METHODS = {"pdf", "docx", "paddleocr", "gemini", "trocr", "mock"}


class DocumentFilter:
    def __init__(self, params: dict[str, str]) -> None:
        self._params = {key: str(value).strip() for key, value in params.items() if str(value).strip()}

    def apply(self, queryset: QuerySet[Document]) -> QuerySet[Document]:
        p = self._params
        if status := self._status("status"):
            queryset = queryset.filter(status=status)
        if excluded := self._status("exclude_status"):
            queryset = queryset.exclude(status=excluded)
        if search := p.get("q"):
            queryset = queryset.filter(
                Q(student__student_number__icontains=search)
                | Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(original_filename__icontains=search)
            )
        if department := p.get("department"):
            queryset = queryset.filter(student__department=department)
        if method := p.get("read_method"):
            if method not in READ_METHODS:
                raise ValidationError({"read_method": [f"Geçersiz okuma yöntemi: {method}"]})
            queryset = queryset.filter(reports__reader_name=method).distinct()
        if form_status := p.get("form_status"):
            if form_status == "YOK":
                queryset = queryset.filter(google_form__isnull=True)
            elif form_status in SubmissionStatus.values:
                queryset = queryset.filter(google_form__status=form_status)
            else:
                raise ValidationError({"form_status": [f"Geçersiz form durumu: {form_status}"]})
        for name, lookup in (
            ("uploaded_from", "created_at__date__gte"),
            ("uploaded_to", "created_at__date__lte"),
            ("start_from", "plan_start__gte"),
            ("start_to", "plan_start__lte"),
        ):
            if value := self._date(name):
                queryset = queryset.filter(**{lookup: value})
        ordering = ORDERINGS.get(p.get("ordering", ""), "-created_at")
        return queryset.order_by(ordering, "-id")

    def _status(self, name: str) -> str | None:
        value = self._params.get(name)
        if value and value not in DocumentStatus.values:
            raise ValidationError({name: [f"Geçersiz statü: {value}"]})
        return value

    def _date(self, name: str) -> date | None:
        value = self._params.get(name)
        if not value:
            return None
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValidationError({name: ["Tarih YYYY-AA-GG biçiminde olmalı."]}) from exc
