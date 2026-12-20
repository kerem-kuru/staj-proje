from typing import Any

from django.conf import settings
from rest_framework import serializers

from internship_forms.serializers import GoogleFormSubmissionSerializer
from readers.ek16 import Ek16Data, low_confidence_threshold
from readers.factory import EXTERNAL_SCAN_READERS, selectable_scan_readers
from validation.models import ValidationReport

from .models import Document
from .policies import policy_for
from .workflow import DocumentStatus, DocumentWorkflow


class ValidationReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = ValidationReport
        fields = ["id", "revision", "is_valid", "summary", "issues", "reader_name", "created_at"]


class DocumentSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    doc_type_display = serializers.CharField(source="get_doc_type_display", read_only=True)
    student_number = serializers.CharField(source="student.student_number", read_only=True)
    student_name = serializers.CharField(source="student.full_name", read_only=True)
    latest_report = serializers.SerializerMethodField()
    extracted_fields = serializers.SerializerMethodField()
    needs_engineer_department = serializers.BooleanField(read_only=True)
    permissions = serializers.SerializerMethodField()
    student_department = serializers.CharField(source="student.department", read_only=True)
    read_method = serializers.SerializerMethodField()
    confidence_threshold = serializers.SerializerMethodField()
    is_processing = serializers.SerializerMethodField()
    google_form = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = [
            "id",
            "doc_type",
            "doc_type_display",
            "status",
            "status_display",
            "original_filename",
            "revision",
            "student_number",
            "student_name",
            "student_department",
            "read_method",
            "confidence_threshold",
            "is_processing",
            "google_form",
            "extracted_data",
            "extracted_fields",
            "admin_note",
            "plan_start",
            "plan_end",
            "plan_weekdays",
            "engineer_department",
            "needs_engineer_department",
            "scan_reader",
            "latest_report",
            "permissions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_latest_report(self, obj: Document) -> dict | None:
        report = obj.reports.first()
        return ValidationReportSerializer(report).data if report else None

    def get_read_method(self, obj: Document) -> str | None:
        report = obj.reports.first()
        return obj.extracted_data.get("read_method") or (report.reader_name if report else None)

    def get_confidence_threshold(self, obj: Document) -> float:
        """Arayüz bu değerin altındaki OCR güven puanlarını "düşük" gösterir (doğrulayıcıyla aynı eşik)."""
        return low_confidence_threshold(self.get_read_method(obj))

    def get_is_processing(self, obj: Document) -> bool:
        """Arayüz bu değer True iken sonucu birkaç saniyede bir yeniden sorar."""
        return obj.status in (DocumentStatus.UPLOADED, DocumentStatus.IN_REVIEW)

    def get_google_form(self, obj: Document) -> dict | None:
        submission = getattr(obj, "google_form", None)
        return GoogleFormSubmissionSerializer(submission).data if submission else None

    def get_extracted_fields(self, obj: Document) -> list[dict[str, Any]]:
        """Okunan bilgiler, formdaki etiketleri ve sırasıyla."""
        if not obj.extracted_data:
            return []
        data = Ek16Data.from_dict(obj.extracted_data)
        return [
            {
                "name": name,
                "label": label,
                "value": obj.extracted_data.get(name),
                "unparsed": data.unparsed.get(name),
                "confidence": data.confidence.get(name),  # yalnızca OCR ile okunan alanlarda
            }
            for name, label, _ in data.labeled_items()
        ]

    def get_permissions(self, obj: Document) -> dict[str, bool]:
        """Arayüzün hangi butonları göstereceğini bilmesi için."""
        user = self.context["request"].user
        policy = policy_for(user)
        can_modify = policy.can_modify(user, obj)
        return {
            "can_reupload": user.is_student
            and can_modify
            and DocumentWorkflow.can_transition(obj.status, DocumentStatus.UPLOADED),
            "can_delete": policy.can_delete(user, obj),
            "can_complete": user.is_admin and DocumentWorkflow.can_transition(obj.status, DocumentStatus.COMPLETED),
            "can_reject": user.is_admin and DocumentWorkflow.can_transition(obj.status, DocumentStatus.REJECTED),
            # Öğrenci tamamlanmamış belgesine, yönetici her belgeye form adresi girebilir
            "can_set_google_form": can_modify,
            "can_submit_google_form": user.is_admin and obj.is_completed and hasattr(obj, "google_form"),
            "can_export_ek17": user.is_admin and obj.is_completed,
        }


class DocumentDetailSerializer(DocumentSerializer):
    reports = ValidationReportSerializer(many=True, read_only=True)

    class Meta(DocumentSerializer.Meta):
        fields = [*DocumentSerializer.Meta.fields, "reports"]
        read_only_fields = fields


class DocumentUploadSerializer(serializers.ModelSerializer):
    """Belge ile öğrencinin seçtiği staj planını ve tarama okuyucusunu birlikte alır.

    `scan_reader` boşsa sistem varsayılanı (SCAN_READER) kullanılır; belgeye her durumda fiilen kullanılacak
    okuyucu kaydedilir (ayar sonradan değişse de belge onay verilmeden dış servise gitmez). Belgeyi kurum
    dışına gönderen okuyucu (Gemini) kullanılacaksa `external_consent` işaretlenmiş olmalıdır (KVKK açık rıza).
    """

    plan_start = serializers.DateField()
    plan_end = serializers.DateField()
    plan_weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6), allow_empty=False
    )
    scan_reader = serializers.CharField(required=False, allow_blank=True, default="", max_length=20)
    external_consent = serializers.BooleanField(required=False, default=False)

    class Meta:
        model = Document
        fields = ["file", "plan_start", "plan_end", "plan_weekdays", "scan_reader", "external_consent"]

    def validate_scan_reader(self, value: str) -> str:
        if value and value not in {option["name"] for option in selectable_scan_readers()}:
            raise serializers.ValidationError("Bu okuma yöntemi şu anda kullanılamıyor.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["plan_end"] < attrs["plan_start"]:
            raise serializers.ValidationError({"plan_end": ["Bitiş tarihi başlangıçtan önce olamaz."]})
        attrs["plan_weekdays"] = sorted(set(attrs["plan_weekdays"]))
        attrs["scan_reader"] = attrs["scan_reader"] or settings.SCAN_READER
        if attrs["scan_reader"] in EXTERNAL_SCAN_READERS and not attrs["external_consent"]:
            raise serializers.ValidationError({"external_consent": [
                "Belgenin Gemini ile okunması için Google'a gönderilmesine onay vermelisiniz."
            ]})
        if attrs["scan_reader"] not in EXTERNAL_SCAN_READERS:
            attrs["external_consent"] = False  # onay yalnızca dış servis seçildiyse kaydedilir
        return attrs


class EngineerDepartmentSerializer(serializers.Serializer):
    engineer_department = serializers.CharField(max_length=150)


class AdminNoteSerializer(serializers.Serializer):
    admin_note = serializers.CharField(allow_blank=True, max_length=2000)


class RejectSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=2000)
