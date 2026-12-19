"""Arka plan işleme: yükleme isteği beklemeden döner, işçi belgeyi sonra denetler."""
import pytest
from django.core.management import call_command

from documents.models import Document
from documents.services.document_service import DocumentService
from documents.services.processing import BackgroundDispatcher, Dispatcher, InlineDispatcher
from documents.workflow import DocumentStatus
from readers.base import DocumentReader, ReaderError

from .test_document_api import PLAN, upload


class QueueDispatcher(Dispatcher):
    """İşleri hemen çalıştırmayıp biriktirir (arka plan kuyruğunun yerine)."""

    def __init__(self) -> None:
        self.jobs = []

    def dispatch(self, job, object_id):
        self.jobs.append((job, object_id))

    def run_all(self):
        for job, object_id in self.jobs:
            job(object_id)


class Exploding(DocumentReader):
    name = "patlayan"

    def _extract(self, content, document):
        raise RuntimeError("beklenmeyen")


@pytest.mark.django_db
class TestBackground:
    def test_upload_returns_uploaded_then_worker_decides(self, monkeypatch, student_client, pdf_file):
        queue = QueueDispatcher()
        monkeypatch.setattr("documents.services.document_service.get_dispatcher", lambda: queue)

        response = upload(student_client, pdf_file())
        assert response.status_code == 201
        assert response.data["status"] == DocumentStatus.UPLOADED
        assert response.data["is_processing"] is True

        queue.run_all()
        detail = student_client.get(f"/api/documents/{response.data['id']}/").data
        assert detail["status"] == DocumentStatus.APPROVED
        assert detail["is_processing"] is False

    def test_unexpected_error_does_not_leave_document_in_review(self, student_profile, pdf_file):
        service = DocumentService(reader=Exploding(), dispatcher=InlineDispatcher())
        document = service.upload(student_profile, pdf_file(), PLAN["plan_start"], PLAN["plan_end"], [0, 1, 2, 3, 4])
        assert document.status == DocumentStatus.REJECTED
        assert "beklenmeyen bir hata" in document.reports.first().issues[0]["message"]

    def test_reader_error_reports_inner_reader_name(self, student_profile, pdf_file):
        class Failing(DocumentReader):
            name = "auto"

            def _extract(self, content, document):
                raise ReaderError("okunamadı", "trocr")

        service = DocumentService(reader=Failing(), dispatcher=InlineDispatcher())
        document = service.upload(student_profile, pdf_file(), PLAN["plan_start"], PLAN["plan_end"], [0, 1, 2, 3, 4])
        assert document.reports.first().reader_name == "trocr"

    def test_background_dispatcher_waits_for_commit(self, django_capture_on_commit_callbacks):
        calls = []
        with django_capture_on_commit_callbacks() as callbacks:
            BackgroundDispatcher().dispatch(calls.append, 7)
        assert len(callbacks) == 1  # iş, kayıt veritabanına yazıldıktan sonra kuyruğa girer

    def test_process_pending_command(self, monkeypatch, student_client, pdf_file):
        queue = QueueDispatcher()
        monkeypatch.setattr("documents.services.document_service.get_dispatcher", lambda: queue)
        doc_id = upload(student_client, pdf_file()).data["id"]  # işçi hiç çalışmadı (sunucu kapandı)

        call_command("process_pending")

        assert Document.objects.get(pk=doc_id).status == DocumentStatus.APPROVED
