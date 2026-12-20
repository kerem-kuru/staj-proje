from django.db.models import QuerySet
from django.http import FileResponse, HttpResponse
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from accounts.permissions import IsAdmin, IsStudent
from documents.exceptions import DocumentLocked
from internship_forms.google_forms import GoogleFormError
from internship_forms.serializers import GoogleFormUrlSerializer
from internship_forms.services import FormSubmissionService
from readers.factory import selectable_scan_readers
from students.models import StudentProfile

from .filters import DocumentFilter
from .models import Document
from .policies import policy_for
from .serializers import (
    AdminNoteSerializer,
    DocumentDetailSerializer,
    DocumentSerializer,
    DocumentUploadSerializer,
    EngineerDepartmentSerializer,
    RejectSerializer,
)
from .services.document_service import DocumentService
from .services.reporting import build_excel_report, build_statistics, form_submissions


class DocumentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Öğrenci kendi belgelerini, admin tüm belgeleri görür. İş kuralları DocumentService'tedir."""

    ADMIN_ACTIONS = {"partial_update", "complete", "reject", "google_form_submit", "stats", "report", "google_forms"}
    STUDENT_ACTIONS = {"create", "reupload", "engineer_department", "scan_readers"}

    def get_permissions(self) -> list[BasePermission]:
        if self.action in self.ADMIN_ACTIONS:
            return [IsAdmin()]
        if self.action in self.STUDENT_ACTIONS:
            return [IsStudent()]
        return [IsAuthenticated()]

    def get_queryset(self) -> QuerySet[Document]:
        queryset = Document.objects.select_related("student", "google_form").prefetch_related("reports")
        queryset = policy_for(self.request.user).scope(queryset, self.request.user)
        return DocumentFilter(self.request.query_params.dict()).apply(queryset)

    def get_serializer_class(self) -> type[BaseSerializer]:
        return DocumentDetailSerializer if self.action == "retrieve" else DocumentSerializer

    def _service(self) -> DocumentService:
        return DocumentService()

    def _detail_response(self, document: Document, code: int = status.HTTP_200_OK) -> Response:
        document = self.get_queryset().get(pk=document.pk)
        return Response(DocumentDetailSerializer(document, context=self.get_serializer_context()).data, status=code)

    def create(self, request: Request) -> Response:
        profile = StudentProfile.objects.filter(user=request.user).first()
        if profile is None:
            raise NotFound("Öğrenci profiliniz bulunamadı.")
        serializer = DocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = self._service().upload(profile, **serializer.validated_data)
        return self._detail_response(document, status.HTTP_201_CREATED)

    def partial_update(self, request: Request, pk: str | None = None) -> Response:
        serializer = AdminNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = self._service().update_note(request.user, self.get_object(), serializer.validated_data["admin_note"])
        return self._detail_response(document)

    def destroy(self, request: Request, pk: str | None = None) -> Response:
        self._service().delete(request.user, self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def reupload(self, request: Request, pk: str | None = None) -> Response:
        serializer = DocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = self._service().reupload(request.user, self.get_object(), **serializer.validated_data)
        return self._detail_response(document)

    @action(detail=False, methods=["get"], url_path="scan-readers")
    def scan_readers(self, request: Request) -> Response:
        """Yükleme ekranında taranmış belge için sunulan okuma yöntemleri (Gemini, anahtar tanımlıysa)."""
        return Response(selectable_scan_readers())

    @action(detail=True, methods=["post"], url_path="engineer-department")
    def engineer_department(self, request: Request, pk: str | None = None) -> Response:
        serializer = EngineerDepartmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        department = serializer.validated_data["engineer_department"]
        document = self._service().set_engineer_department(request.user, self.get_object(), department)
        return self._detail_response(document)

    @action(detail=True, methods=["post"])
    def complete(self, request: Request, pk: str | None = None) -> Response:
        document = self._service().complete(self.get_object())
        return self._detail_response(document)

    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: str | None = None) -> Response:
        serializer = RejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = self._service().reject(self.get_object(), serializer.validated_data["note"])
        return self._detail_response(document)

    # --- Google Form --------------------------------------------------------------

    @action(detail=True, methods=["put"], url_path="google-form")
    def google_form(self, request: Request, pk: str | None = None) -> Response:
        """Form adresini doğrulayıp kaydeder. Geçersizse 400 döner; arayüz pop-up uyarı gösterir."""
        document = self.get_object()
        if not policy_for(request.user).can_modify(request.user, document):
            raise DocumentLocked() if document.is_completed else DocumentLocked("Bu belgeyi değiştirme yetkiniz yok.")
        serializer = GoogleFormUrlSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            FormSubmissionService().attach(document, serializer.validated_data["form_url"])
        except GoogleFormError as exc:
            raise ValidationError({"form_url": [str(exc)]}) from exc
        return self._detail_response(document)

    @action(detail=True, methods=["post"], url_path="google-form/submit")
    def google_form_submit(self, request: Request, pk: str | None = None) -> Response:
        """Yönetici: tamamlanmış belgenin bilgilerini forma şimdi (yeniden) gönderir."""
        document = self.get_object()
        submission = getattr(document, "google_form", None)
        if submission is None:
            raise ValidationError({"form_url": ["Öğrenci bu başvuru için Google Form adresi girmemiş."]})
        if not document.is_completed:
            raise ValidationError({"status": ["Form yalnızca Tamamlandı statüsündeki belge için gönderilir."]})
        FormSubmissionService().submit(submission)
        return self._detail_response(document)

    # --- Yönetici raporları -----------------------------------------------------------

    @action(detail=False, methods=["get"])
    def stats(self, request: Request) -> Response:
        """Filtrelenmiş başvuruların özet istatistikleri (liste ile aynı filtreler)."""
        data = build_statistics(self.get_queryset())
        data["departments"] = sorted(
            StudentProfile.objects.order_by().values_list("department", flat=True).distinct()
        )
        return Response(data)

    @action(detail=False, methods=["get"], url_path="google-forms")
    def google_forms(self, request: Request) -> Response:
        """Filtrelenmiş başvuruların Google Form kayıtları ve forma gönderilen yanıtlar."""
        return Response(form_submissions(self.get_queryset()))

    @action(detail=False, methods=["get"])
    def report(self, request: Request) -> HttpResponse:
        """Filtrelenmiş başvuruların Excel raporu (bulgular dahil)."""
        content = build_excel_report(self.get_queryset())
        response = HttpResponse(
            content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        filename = f"basvuru-raporu-{timezone.localdate():%Y%m%d}.xlsx"
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    @action(detail=True, methods=["get"])
    def download(self, request: Request, pk: str | None = None) -> FileResponse:
        document = self.get_object()
        if not document.file:
            raise NotFound("Belgeye ait dosya bulunamadı.")
        return FileResponse(document.file.open("rb"), as_attachment=True, filename=document.original_filename)
