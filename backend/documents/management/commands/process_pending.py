"""Sunucu kapanırken arka plan kuyruğunda kalan belgeleri yeniden denetler.

Arka plan işçisi web sunucusunun belleğinde çalışır; sunucu yeniden başlatılırsa 'Yüklendi'
ya da 'İnceleniyor' statüsünde bekleyen belgeler bu komutla işlenir:

    python manage.py process_pending
"""
from django.core.management.base import BaseCommand

from documents.models import Document
from documents.services.document_service import DocumentService
from documents.services.processing import InlineDispatcher
from documents.workflow import DocumentStatus


class Command(BaseCommand):
    help = "Yüklendi / İnceleniyor statüsünde kalan belgeleri denetler."

    def handle(self, *args, **options) -> None:
        pending = Document.objects.filter(status__in=[DocumentStatus.UPLOADED, DocumentStatus.IN_REVIEW]).order_by("created_at")
        service = DocumentService(dispatcher=InlineDispatcher())
        count = 0
        for document in pending:
            result = service.process(document)
            count += 1
            self.stdout.write(f"#{document.pk}: {result.get_status_display()}")
        self.stdout.write(self.style.SUCCESS(f"{count} belge işlendi."))
