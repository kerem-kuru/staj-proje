"""OCR okuma hatasına tolerans: el yazısından okunan değer öğrencinin kaydına yeterince benziyorsa
okuma hatası sayılır.

StudentIdentityValidator bu kararla uyuşmazlığı uyarıya çevirir; FieldFormatValidator da aynı alanın
biçimini ayrıca denetlemez. Aksi hâlde kayda %96 benzediği için kabul edilen 'rashadalyev@ogrenciedutr'
aynı belgede bir de "geçerli bir e-posta adresi değil" hatası alırdı: kabul edilen şey okunan metin
değil, kayıttaki değerdir ve onun biçimi veri seti içe aktarılırken zaten denetlenmiştir.
"""
import re

from django.conf import settings

from readers.ek16 import Ek16Data
from readers.ocr.postprocess import fold, levenshtein

from ..context import ValidationContext

# Belgedeki alan -> öğrenci kaydındaki alan. Kimlik no, öğrenci no, tarih ve telefon gibi alanlar her zaman
# birebir karşılaştırılır; tolerans yalnızca serbest metin alanlarına tanınır.
OCR_TOLERANT_FIELDS = {"student_full_name": "full_name", "home_address": "home_address", "student_email": "email"}


def similarity(a: str, b: str) -> float:
    """1 - uzaklık / uzun metnin uzunluğu (aksan, büyük/küçük harf ve noktalama yok sayılır)."""
    a, b = re.sub(r"[\W_]+", "", fold(a)), re.sub(r"[\W_]+", "", fold(b))
    if not a and not b:
        return 1.0
    return 1 - levenshtein(a, b) / max(len(a), len(b))


def record_similarity(data: Ek16Data, context: ValidationContext, field_name: str) -> float | None:
    """OCR ile okunmuş toleranslı alanın kayda benzerliği; karşılaştırılamıyorsa None."""
    profile_field = OCR_TOLERANT_FIELDS.get(field_name)
    if not data.is_ocr or profile_field is None or context.student is None:
        return None
    value, record = getattr(data, field_name), getattr(context.student, profile_field)
    if value in (None, "") or record in (None, ""):
        return None
    return similarity(str(value), str(record))


def accepted_as_misread(data: Ek16Data, context: ValidationContext, field_name: str) -> bool:
    score = record_similarity(data, context, field_name)
    return score is not None and score >= settings.OCR["MATCH_SIMILARITY"]
