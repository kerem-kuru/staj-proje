import json
from collections import Counter
from urllib.parse import quote

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.views import APIView

from accounts.permissions import IsAdmin

from .services import Ek17ExcelExporter, completed_documents, ek17_filename


class Ek17ExportView(APIView):
    """Tamamlanan başvurulardan Ek-17 (Staj Başvuru Listesi) Excel dosyası üretir.

    ?ids=1,2,3       yalnızca seçilen belgeler
    ?department=...  bir bölümün tüm tamamlanan belgeleri
    Parametre verilmezse tüm tamamlanan belgeler, bölüm başına bir sayfa olarak listelenir.
    """

    permission_classes = [IsAdmin]

    def get(self, request: Request) -> HttpResponse:
        documents = completed_documents()
        ids = request.query_params.get("ids", "").strip()
        if ids:
            try:
                id_list = [int(part) for part in ids.split(",") if part.strip()]
            except ValueError as exc:
                raise ValidationError({"ids": ["Belge numaraları virgülle ayrılmış sayılar olmalı."]}) from exc
            documents = documents.filter(pk__in=id_list)
            if documents.count() != len(set(id_list)):
                raise ValidationError({"ids": ["Ek-17 yalnızca Tamamlandı statüsündeki belgelerden üretilir."]})
        if department := request.query_params.get("department", "").strip():
            documents = documents.filter(student__department=department)
        documents = list(documents)
        if not documents:
            raise ValidationError({"ids": ["Ek-17 için tamamlanmış belge bulunamadı."]})

        user = request.user
        prepared_by = f"{user.first_name} {user.last_name}".strip()
        content = Ek17ExcelExporter(today=timezone.localdate()).export(documents, prepared_by)
        response = HttpResponse(content, content_type=Ek17ExcelExporter.content_type)
        response["Content-Disposition"] = f'attachment; filename="{ek17_filename(documents)}"'
        # Her bölüm ayrı sayfadır; arayüz hangi sayfada kaç öğrenci olduğunu gösterir (başlık ASCII olmalı).
        sheets = Counter(doc.student.department for doc in documents)
        response["X-Ek17-Sheets"] = quote(json.dumps(sorted(sheets.items()), ensure_ascii=False))
        return response
