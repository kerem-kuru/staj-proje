from django.conf import settings

from readers.ek16 import Ek16Data, low_confidence_threshold

from ..context import ValidationContext
from ..types import Severity, ValidationIssue
from .base import BaseValidator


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
