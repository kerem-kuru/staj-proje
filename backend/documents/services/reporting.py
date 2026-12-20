"""Yönetici raporları: filtrelenmiş başvuruların özet istatistikleri ve Excel dökümü.

İstatistikler her belgenin SON denetim raporuna göre hesaplanır (eski revizyonlardaki hatalar
düzeltilmiş olabilir). En sık hatalar, bulguların `code` alanına göre sayılır.
"""
import io
from collections import Counter
from typing import Any

from django.db.models import Count, QuerySet
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from internship_forms.models import SubmissionStatus
from readers.ek16 import IMAGE_READ_METHODS, Ek16Data, low_confidence_threshold
from validation.models import ValidationReport

from ..models import Document
from ..workflow import DocumentStatus

ISSUE_LABELS = {
    "required_fields": "Boş bırakılan zorunlu alan",
    "unparsed_values": "Anlaşılamayan değer",
    "student_identity": "Veri setiyle uyuşmazlık",
    "national_id_format": "Kimlik numarası",
    "email_format": "E-posta biçimi",
    "phone_format": "Telefon biçimi",
    "address_format": "Adres biçimi",
    "academic_year": "Öğretim yılı",
    "internship_dates": "Teslim tarihi / staj tarihleri",
    "work_days": "Staj gün sayısı",
    "engineer_count": "Mühendis sayısı",
    "health_status": "Sağlık yardım statüsü",
    "internship_conditions": "Yurtdışı / ücretli staj",
    "signatures": "Kaşe, imza ve onay kısımları",
    "ocr_confidence": "Düşük güvenle okunan alan",
    "reader_error": "Belge okunamadı",
}
READ_METHOD_LABELS = {
    "pdf": "PDF (metin katmanı)",
    "docx": "Word (.docx)",
    "paddleocr": "Tarama / fotoğraf (PaddleOCR)",
    "gemini": "Tarama / fotoğraf (Gemini)",
    "trocr": "OCR (TrOCR)",
    "mock": "Deneme okuyucu",
}


def latest_reports(documents: QuerySet[Document]) -> dict[int, ValidationReport]:
    reports: dict[int, ValidationReport] = {}
    for report in ValidationReport.objects.filter(document__in=documents).order_by("document_id", "-created_at", "-id"):
        reports.setdefault(report.document_id, report)
    return reports


def build_statistics(documents: QuerySet[Document]) -> dict[str, Any]:
    reports = latest_reports(documents)
    status_counts = dict(documents.order_by().values_list("status").annotate(n=Count("id")))
    department_counts = documents.order_by().values_list("student__department").annotate(n=Count("id")).order_by("-n")
    form_counts = dict(documents.order_by().values_list("google_form__status").annotate(n=Count("id")))

    issue_counter: Counter[str] = Counter()
    field_counter: Counter[str] = Counter()
    method_counter: Counter[str] = Counter()
    confidences: list[float] = []
    warnings = errors = 0
    for report in reports.values():
        method_counter[report.reader_name] += 1
        codes_in_report = set()
        for issue in report.issues:
            if issue["severity"] == "error":
                errors += 1
                codes_in_report.add(issue["code"])
                if issue.get("field"):
                    field_counter[issue["field"]] += 1
            else:
                warnings += 1
        issue_counter.update(codes_in_report)  # bir belgede aynı türden birden çok hata bir kez sayılır
    low_confidence = 0
    for confidence, read_method in documents.values_list("extracted_data__confidence", "extracted_data__read_method"):
        if isinstance(confidence, dict):
            values = [float(v) for v in confidence.values()]
            confidences.extend(values)
            threshold = low_confidence_threshold(read_method)
            low_confidence += sum(1 for v in values if v < threshold)

    total = documents.count()
    return {
        "total": total,
        "by_status": [
            {"status": status.value, "label": status.label, "count": status_counts.get(status.value, 0)}
            for status in DocumentStatus
        ],
        "by_department": [{"department": dept, "count": n} for dept, n in department_counts],
        "by_read_method": [
            {"method": method, "label": READ_METHOD_LABELS.get(method, method), "count": n}
            for method, n in method_counter.most_common()
        ],
        "top_issues": [
            {"code": code, "label": ISSUE_LABELS.get(code, code), "documents": n}
            for code, n in issue_counter.most_common(10)
        ],
        "top_fields": [
            {"field": field, "label": _label(field), "count": n} for field, n in field_counter.most_common(10)
        ],
        "form_submissions": [
            {"status": status.value, "label": status.label, "count": form_counts.get(status.value, 0)}
            for status in SubmissionStatus
        ]
        + [{"status": "YOK", "label": "Form adresi girilmemiş", "count": form_counts.get(None, 0)}],
        "totals": {"errors": errors, "warnings": warnings},
        "ocr": {
            "documents": sum(method_counter.get(method, 0) for method in IMAGE_READ_METHODS),
            "fields": len(confidences),
            "average_confidence": round(sum(confidences) / len(confidences), 3) if confidences else None,
            "low_confidence_fields": low_confidence,
        },
    }


def _label(field: str) -> str:
    try:
        return Ek16Data.label_for(field)
    except KeyError:
        return field


REPORT_HEADERS = (
    ("#", 6), ("Öğrenci No", 12), ("Ad Soyad", 22), ("Bölüm", 24), ("Statü", 13), ("Rev.", 5),
    ("Okuma yöntemi", 16), ("Hata", 6), ("Uyarı", 6), ("Staj başlangıç", 13), ("Staj bitiş", 12),
    ("Staj yeri", 26), ("Google Form", 18), ("Bulgular", 80), ("Yüklenme", 17),
)


def build_excel_report(documents: QuerySet[Document]) -> bytes:
    reports = latest_reports(documents)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Başvurular"
    header_fill = PatternFill("solid", fgColor="1F3A5F")
    for column, (title, width) in enumerate(REPORT_HEADERS, start=1):
        cell = sheet.cell(row=1, column=column, value=title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.column_dimensions[get_column_letter(column)].width = width
    sheet.freeze_panes = "A2"

    for row, document in enumerate(documents.select_related("student"), start=2):
        report = reports.get(document.pk)
        issues = report.issues if report else []
        data = document.extracted_data or {}
        form = getattr(document, "google_form", None)
        values = [
            document.pk,
            document.student.student_number,
            document.student.full_name,
            document.student.department,
            document.get_status_display(),
            document.revision,
            READ_METHOD_LABELS.get(report.reader_name, report.reader_name) if report else "",
            sum(1 for i in issues if i["severity"] == "error"),
            sum(1 for i in issues if i["severity"] != "error"),
            data.get("start_date") or "",
            data.get("end_date") or "",
            data.get("company_name") or "",
            form.get_status_display() if form else "Girilmemiş",
            "\n".join(f"[{'Hata' if i['severity'] == 'error' else 'Uyarı'}] {i['message']}" for i in issues),
            document.created_at.strftime("%d.%m.%Y %H:%M"),
        ]
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row, column=column, value=value)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    sheet.auto_filter.ref = sheet.dimensions

    stats = build_statistics(documents)
    summary = workbook.create_sheet("Özet")
    summary.column_dimensions["A"].width = 40
    summary.column_dimensions["B"].width = 12
    rows: list[tuple[Any, Any]] = [("Toplam başvuru", stats["total"]), ("", "")]
    rows += [("Statü", "Adet")] + [(s["label"], s["count"]) for s in stats["by_status"]] + [("", "")]
    rows += [("Bölüm", "Adet")] + [(d["department"], d["count"]) for d in stats["by_department"]] + [("", "")]
    rows += [("En sık hata türü", "Belge")] + [(i["label"], i["documents"]) for i in stats["top_issues"]]
    for row in rows:
        summary.append(row)
        if row[1] in ("Adet", "Belge"):
            for cell in summary[summary.max_row]:
                cell.font = Font(bold=True)

    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()
