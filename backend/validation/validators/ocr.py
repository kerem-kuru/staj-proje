from django.conf import settings

from readers.ek16 import Ek16Data, low_confidence_threshold

from ..context import ValidationContext
from ..types import Severity, ValidationIssue
from .base import BaseValidator


READER_NAMES = {"gemini": "Gemini", "paddleocr": "PaddleOCR", "trocr": "TrOCR"}


class ReaderFallbackValidator(BaseValidator):
    """Öğrencinin seçtiği okuyucu (Gemini) geçici olarak kullanılamadığı için belge yedek okuyucuyla
    (PaddleOCR) okunduysa bunu uyarı olarak bildirir. Onayı engellemez; öğrenci isterse daha sonra
    seçtiği okuyucuyla yeniden yükleyebilir."""

    code = "reader_fallback"
    description = "Seçilen okuyucu yerine yedek okuyucu kullanıldı"

    def validate(self, data: Ek16Data, context: ValidationContext) -> list[ValidationIssue]:
        if not data.fallback_from:
            return []
        chosen = READER_NAMES.get(data.fallback_from, data.fallback_from)
        used = READER_NAMES.get(data.read_method or "", data.read_method or "yedek okuyucu")
        # Nedenin yalnızca ilk cümleciği: okuyucu mesajlarındaki "yeniden yükleyin" önerisi burada tekrarlanmasın
        cause = (data.fallback_reason or "").split(";")[0].strip().rstrip(".")
        reason = f" ({cause})" if cause else ""
        return [
            self._issue(
                None,
                f"Belge {chosen} ile okunamadı{reason}; bunun yerine {used} ile okundu. El yazısında okuma "
                f"hataları olabilir; sonuç yanlışsa belgeyi daha sonra {chosen} seçerek yeniden yükleyin.",
                Severity.WARNING,
            )
        ]


class OcrConfidenceValidator(BaseValidator):
    """El yazısından (PaddleOCR / TrOCR) okunan alanlardan modelin emin olmadıklarını raporlar.

    Güven puanı, modelin her harf parçası için verdiği olasılıkların geometrik ortalamasıdır.
    Eşiğin altındaki alanlar onayı engellemez (uyarıdır); ancak öğrenci ve yönetici okunan
    değerin doğru olup olmadığını kontrol etmelidir.
    """

    code = "ocr_confidence"
    description = "El yazısından okunan alanların güvenilirliği"

    def validate(self, data: Ek16Data, context: ValidationContext) -> list[ValidationIssue]:
        if not data.is_ocr:
            return []
        threshold = low_confidence_threshold(data.read_method)
        issues: list[ValidationIssue] = []
        for field_name, score in data.confidence.items():
            if score >= threshold:
                continue
            value = getattr(data, field_name, None)
            if value in (None, ""):
                continue  # boş alanı RequiredFieldsValidator raporlar
            if isinstance(value, bool):
                value = "E" if value else "H"  # formdaki yazımıyla göster
            label = Ek16Data.label_for(field_name)
            issues.append(
                self._issue(
                    field_name,
                    f"'{label}' el yazısından düşük güvenle (%{round(score * 100)}) '{value}' olarak okundu; "
                    "değeri kontrol edin, gerekirse daha okunaklı yazıp yeniden yükleyin.",
                    Severity.WARNING,
                )
            )
        return issues
