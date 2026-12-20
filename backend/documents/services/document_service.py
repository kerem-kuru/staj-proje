"""Belge iş akışı: yükleme, denetim, yeniden yükleme, tamamlama, silme.

View'lar yalnızca bu servisi çağırır; statü ve yetki kuralları burada uygulanır.
Denetim (okuma + kurallar) ve Google Form gönderimi `Dispatcher` üzerinden çalışır:
canlı sistemde arka plan işçisinde, testlerde istek içinde.
"""
import logging
from datetime import date

from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import User
from readers.base import DocumentReader, ReaderError
from readers.factory import get_document_reader
from students.models import StudentProfile
from validation.context import ValidationContext
from validation.engine import ValidationEngine
from validation.reports import create_reader_failure_report, create_report

from internship_forms.services import FormSubmissionService

from ..exceptions import DocumentLocked
from ..models import Document
from ..policies import policy_for
from ..workflow import DocumentStatus
from .processing import Dispatcher, get_dispatcher

logger = logging.getLogger(__name__)

UNEXPECTED_MESSAGE = "Belge işlenirken beklenmeyen bir hata oluştu. Lütfen belgeyi yeniden yükleyin."


class DocumentService:
    def __init__(
        self,
        reader: DocumentReader | None = None,
        engine: ValidationEngine | None = None,
        dispatcher: Dispatcher | None = None,
        forms: FormSubmissionService | None = None,
    ) -> None:
        self._reader = reader or get_document_reader()
        self._engine = engine or ValidationEngine.default()
        self._dispatcher = dispatcher or get_dispatcher()
        self._forms = forms or FormSubmissionService()

    # --- Öğrenci işlemleri -----------------------------------------------

    def upload(
        self,
        student: StudentProfile,
        file: UploadedFile,
        plan_start: date,
        plan_end: date,
        plan_weekdays: list[int],
        scan_reader: str = "",
        external_consent: bool = False,
    ) -> Document:
        with transaction.atomic():
            document = Document(
                student=student,
                file=file,
                original_filename=file.name,
                plan_start=plan_start,
                plan_end=plan_end,
                plan_weekdays=plan_weekdays,
            )
            document.choose_scan_reader(scan_reader, timezone.now() if external_consent else None)
            document.save()
        return self._schedule(document)

    def reupload(
        self,
        user: User,
        document: Document,
        file: UploadedFile,
        plan_start: date,
        plan_end: date,
        plan_weekdays: list[int],
        scan_reader: str = "",
        external_consent: bool = False,
    ) -> Document:
        self._ensure_can_modify(user, document)
        old_file_name = document.file.name
        with transaction.atomic():
            document.replace_file(file, plan_start, plan_end, plan_weekdays)
            document.choose_scan_reader(scan_reader, timezone.now() if external_consent else None)
            document.save()
        if old_file_name:
            document.file.storage.delete(old_file_name)
        return self._schedule(document)

    def set_engineer_department(self, user: User, document: Document, department: str) -> Document:
        self._ensure_can_modify(user, document)
        document.engineer_department = department.strip()
        document.save(update_fields=["engineer_department", "updated_at"])
        return document

    # --- Denetim ------------------------------------------------------------

    def _schedule(self, document: Document) -> Document:
        """Denetimi işçiye verir. Arka plan kipinde belge 'Yüklendi' statüsünde döner."""
        self._dispatcher.dispatch(self.process_by_id, document.pk)
        document.refresh_from_db()
        return document

    def process_by_id(self, document_id: int) -> Document | None:
        document = Document.objects.select_related("student").filter(pk=document_id).first()
        if document is None:  # işçi sıraya aldıktan sonra belge silinmiş olabilir
            return None
        return self.process(document)

    def process(self, document: Document) -> Document:
        """Belgeyi okur, kurallara göre denetler ve sonuca göre statüsünü belirler.

        Önce 'İnceleniyor' statüsü kaydedilir (arayüz ilerlemeyi görsün); okuma (OCR) işlem
        dışında yapılır, sonuç tek bir işlemle yazılır.
        """
        if document.status == DocumentStatus.UPLOADED:
            document.transition_to(DocumentStatus.IN_REVIEW)
            document.save(update_fields=["status", "updated_at"])
        elif document.status != DocumentStatus.IN_REVIEW:
            return document  # zaten sonuçlanmış

        try:
            data = self._reader.read(document)
        except ReaderError as exc:
            logger.warning("Belge #%s okunamadı: %s", document.pk, exc)
            return self._fail(document, str(exc), exc.reader_name or self._reader.name)
        except Exception:
            logger.exception("Belge #%s işlenirken beklenmeyen hata", document.pk)
            return self._fail(document, UNEXPECTED_MESSAGE, self._reader.name)

        result = self._engine.run(data, ValidationContext.for_document(document))
        with transaction.atomic():
            create_report(document, result, data.read_method or self._reader.name)
            document.extracted_data = data.to_dict()
            document.transition_to(DocumentStatus.APPROVED if result.is_valid else DocumentStatus.REJECTED)
            document.save(update_fields=["status", "extracted_data", "updated_at"])
        return document

    def _fail(self, document: Document, message: str, reader_name: str) -> Document:
        with transaction.atomic():
            create_reader_failure_report(document, message, reader_name)
            document.transition_to(DocumentStatus.REJECTED)
            document.save(update_fields=["status", "updated_at"])
        return document

    # --- Admin işlemleri ------------------------------------------------------

    def complete(self, document: Document) -> Document:
        """Tamamlandı'ya geçer; öğrenci Google Form adresi girdiyse bilgiler forma gönderilir."""
        with transaction.atomic():
            document.transition_to(DocumentStatus.COMPLETED)
            document.save(update_fields=["status", "updated_at"])
            if self._forms.has_pending(document):
                self._dispatcher.dispatch(self._forms.submit_by_document_id, document.pk)
        document.refresh_from_db()
        return document

    def reject(self, document: Document, note: str) -> Document:
        if not note.strip():
            raise ValidationError({"note": ["Geri çevirme gerekçesi yazılmalı."]})
        document.transition_to(DocumentStatus.REJECTED)
        document.admin_note = note.strip()
        document.save(update_fields=["status", "admin_note", "updated_at"])
        return document

    def update_note(self, user: User, document: Document, note: str) -> Document:
        self._ensure_can_modify(user, document)
        document.admin_note = note.strip()
        document.save(update_fields=["admin_note", "updated_at"])
        return document

    # --- Ortak ------------------------------------------------------------------

    def delete(self, user: User, document: Document) -> None:
        if not policy_for(user).can_delete(user, document):
            raise DocumentLocked() if document.is_completed else DocumentLocked("Bu belgeyi silme yetkiniz yok.")
        file_name = document.file.name
        document.delete()
        if file_name:
            document.file.storage.delete(file_name)

    def _ensure_can_modify(self, user: User, document: Document) -> None:
        if not policy_for(user).can_modify(user, document):
            raise DocumentLocked() if document.is_completed else DocumentLocked("Bu belgeyi değiştirme yetkiniz yok.")
