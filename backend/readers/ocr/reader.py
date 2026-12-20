"""OCR tabanlı Ek-16 okuyucu: taranmış PDF, JPEG ve PNG belgeler için.

Tanıyıcı değiştirilebilir: PaddleOcrFormReader PaddleOCR (PP-OCR), OcrFormReader TrOCR kullanır.

İşlem hattı (her adım ayrı bir sınıf/fonksiyondadır):

  1. Sayfa görüntüsü   load_page_image: PDF ise ilk sayfa 200 DPI'da çizilir, fotoğrafın yönü düzeltilir.
  2. Hizalama           FormAligner: ORB + RANSAC homografi ile sayfa boş şablonun üzerine oturtulur.
  3. Hücre kırpma       Şablondaki her alanın değer hücresi hizalanmış sayfadan kesilir.
  4. Temizleme          Şablonun basılı çizgi ve etiketleri maskelenir; geriye yalnızca kullanıcının
                        yazdığı mürekkep kalır.
  5. Boş alan kontrolü  Mürekkep oranı eşiğin altındaki hücre boş sayılır (tanıyıcıya hiç verilmez;
                        model boş görüntüde uydurma metin üretebildiği için bu adım şarttır).
  6. Satır bölütleme    Yatay izdüşüm profili ile çok satırlı hücreler (adres) satırlara ayrılır.
  7. Tanıma             Tüm satırlar tek seferde, toplu (batch) olarak tanıyıcıya verilir. E-posta
                        hücrelerinde '@' okunmadıysa kısıtlı kod çözme ile aranır (ctc.py).
  8. Son işlem          FieldPostprocessor alan türüne göre düzeltir (rakam karışıklıkları, tarih,
                        telefon, E/H, sözlük destekli Türkçe karakter geri kazanımı).
  9. İşaret/kaşe/imza   Onay kutucukları, kaşe-imza alanı ve onay kutularındaki mürekkep oranından
                        anlaşılır (bunlar metin değildir, tanıyıcı kullanılmaz).

Sonuç diğer okuyucularla aynı `Ek16Data` yapısıdır; denetim kuralları değişmeden çalışır.
"""
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import cv2
import numpy as np
from django.conf import settings

from ..base import DocumentReader
from ..ek16 import Ek16Data
from ..form_layout import split_combined_cells
from .alignment import FormAligner
from .imaging import crop_line, ink_ratio, load_page_image, split_lines, user_ink
from .postprocess import FieldPostprocessor
from .recognizer import Recognition, TextRecognizer, shared_paddleocr, shared_trocr
from .template import FormTemplate, load_template

if TYPE_CHECKING:
    from documents.models import Document

# Mürekkep oranı eşikleri (hizalanmış, şablonu temizlenmiş hücrede mürekkep piksellerinin payı)
BLANK_CELL_RATIO = 0.002  # altı: alan boş
CHECKBOX_MARK_RATIO = 0.03  # üstü: kutucuk işaretlenmiş
STAMP_RATIO = 0.008  # üstü: kaşe/imza var
APPROVAL_RATIO = 0.003  # üstü: onay kutusuna bir şey yazılmış/imzalanmış

# Hücreden okunan değer -> confidence sözlüğünde hangi Ek16Data alanlarına yazılacağı
# E-posta taşıyan hücreler: tanıyıcı bunlarda tam bir '@' arar (kısıtlı kod çözme, PaddleOCR)
EMAIL_CELLS = frozenset({"company_email", "supervisor_email", "_contact"})
CELL_TO_FIELDS = {"_contact": ("student_email", "student_phone"), "national_id": ("national_id", "nationality")}


@dataclass(frozen=True)
class _CellCrop:
    cell: str
    images: list[Any]


class OcrFormReader(DocumentReader):
    name = "trocr"

    def __init__(
        self,
        recognizer: TextRecognizer | None = None,
        aligner: FormAligner | None = None,
        template: FormTemplate | None = None,
    ) -> None:
        self._recognizer = recognizer
        self._aligner = aligner or FormAligner()
        self._template = template

    @property
    def recognizer(self) -> TextRecognizer:
        if self._recognizer is None:
            self._recognizer = self._default_recognizer()
        return self._recognizer

    def _default_recognizer(self) -> TextRecognizer:
        """Ayarlardaki tanıyıcı modeli; alt sınıflar farklı bir model seçer."""
        ocr = settings.OCR
        return shared_trocr(ocr["MODEL"], ocr["DEVICE"], ocr["NUM_BEAMS"], ocr["BATCH_SIZE"])

    def _extract(self, content: bytes, document: "Document") -> Ek16Data:
        page = load_page_image(content, document.original_filename)
        return self.read_image(page, lexicon_for(document))

    def read_image_bytes(self, image: bytes, document: "Document") -> Ek16Data:
        """Word içine yapıştırılmış taranmış sayfa gibi, dosyadan çıkarılmış görüntüyü okur."""
        data = self.read_image(load_page_image(image, "sayfa.png"), lexicon_for(document))
        data.read_method = self.name
        return data

    def read_image(self, page: np.ndarray, lexicon: dict[str, list[str]] | None = None) -> Ek16Data:
        template = self._template or load_template()
        aligned = self._aligner.align(page, template).image

        crops = [self._crop_cell(aligned, template, cell, bbox) for cell, bbox in template.layout.field_cells.items()
                 if cell != "health_status"]
        flat = [image for crop in crops for image in crop.images]
        email_groups = [crop.cell if crop.cell in EMAIL_CELLS else None for crop in crops for _ in crop.images]
        recognitions = iter(self.recognizer.recognize_fields(flat, email_groups))

        ocr_text: dict[str, str] = {}
        confidence: dict[str, float] = {}
        for crop in crops:
            lines: list[Recognition] = [next(recognitions) for _ in crop.images]
            ocr_text[crop.cell] = " ".join(r.text for r in lines if r.text).strip()
            if lines:
                score = round(min(r.confidence for r in lines), 3)
                for field_name in CELL_TO_FIELDS.get(crop.cell, (crop.cell,)):
                    confidence[field_name] = score

        raw = FieldPostprocessor(lexicon).process(ocr_text)
        raw["health_status"] = self._health_marks(aligned, template)
        contact = raw.get("_contact", "")
        raw = split_combined_cells(raw)
        if " / " in contact:
            # Son işlem hücreyi zaten e-posta ve telefona ayırdı. Ortak ayırıcı '@' içermeyen (yanlış okunmuş)
            # e-postayı telefona katardı; OCR'da yanlış okunan e-posta "boş" değil "hatalı" raporlanmalı.
            raw["student_email"], raw["student_phone"] = contact.split(" / ", 1)

        data = Ek16Data.from_raw(raw)
        data.confidence = confidence
        data.ocr_text = {cell: text for cell, text in ocr_text.items() if text}
        layout = template.layout
        data.has_company_stamp = self._ink(aligned, template, layout.stamp_region) > STAMP_RATIO
        data.has_student_signature = self._ink(aligned, template, layout.approval_box) > APPROVAL_RATIO
        data.has_advisor_entry = self._ink(aligned, template, layout.advisor_box) > APPROVAL_RATIO
        return data

    # --- Yardımcılar ------------------------------------------------------------

    def _crop_cell(self, aligned: np.ndarray, template: FormTemplate, cell: str, bbox: Any) -> _CellCrop:
        box = template.to_pixels(bbox, inset=1.5)
        ink = user_ink(aligned, template.ink_mask, box)
        if ink_ratio(ink) < BLANK_CELL_RATIO:
            return _CellCrop(cell, [])  # boş alan: tanıyıcıya gönderilmez
        x0, y0, x1, y1 = box
        cell_gray = aligned[y0:y1, x0:x1]
        return _CellCrop(cell, [crop_line(cell_gray, ink, line) for line in split_lines(ink)])

    def _ink(self, aligned: np.ndarray, template: FormTemplate, bbox: Any) -> float:
        """Kaşe/imza ve onay kutularındaki mürekkep oranı. Hizalamadaki piksel altı kayma basılı
        metnin kenarında 1 piksel genişliğinde şeritler bırakır; kalem izi en az 2-3 piksel kalınlığında
        olduğu için 2x2 açma (opening) şeritleri siler, gerçek imza ve yazıyı korur."""
        ink = user_ink(aligned, template.ink_mask, template.to_pixels(bbox, inset=1.5))
        return ink_ratio(cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)))

    def _health_marks(self, aligned: np.ndarray, template: FormTemplate) -> str:
        """Sağlık yardım statüsü kutucuklarını PDF okuyucunun ürettiği metin biçimine çevirir ('2-☒')."""
        lines = []
        for option, (x0, top, x1, bottom) in sorted(template.layout.health_boxes.items()):
            # Kutucuğun kendisi ve sağındaki boşluk (öğrenci 'X'i çoğu zaman kutunun yanına koyar)
            region = (x0 + 6, top - 1, x1 + 22, bottom + 1)
            ratio = ink_ratio(user_ink(aligned, template.ink_mask, template.to_pixels(region)))
            lines.append(f"{option}-{'☒' if ratio > CHECKBOX_MARK_RATIO else '☐'}")
        return "\n".join(lines)


class PaddleOcrFormReader(OcrFormReader):
    """Aynı işlem hattı (hizalama, kırpma, boş alan, satır bölme, son işlem); tanıma PaddleOCR (PP-OCR) ile."""

    name = "paddleocr"

    def _default_recognizer(self) -> TextRecognizer:
        paddle = settings.PADDLEOCR
        return shared_paddleocr(paddle["MODEL_TYPE"], paddle["VERSION"], paddle["LANG"], settings.OCR["BATCH_SIZE"])


def lexicon_for(document: Any) -> dict[str, list[str]]:
    """Sözlük destekli düzeltme için beklenen yazımlar: öğrencinin kaydı ve bilinen bölüm adları."""
    student = getattr(document, "student", None)
    if student is None:
        return {}
    from students.models import StudentProfile

    departments = list(StudentProfile.objects.values_list("department", flat=True).distinct())
    return {
        "student_full_name": [student.full_name],
        "home_address": [student.home_address],
        "department": [student.department, *departments],
        "student_email": [student.email],
    }
