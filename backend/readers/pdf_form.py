"""Metin katmanı olan Ek-16'yı (Word'de doldurulup PDF olarak kaydedilmiş) tablo hücrelerinden okur.

Form dört tablodan oluşur: ÖĞRENCİNİN, STAJ YAPILAN YERİN, İŞVEREN VEYA YETKİLİNİN ve
onay kutuları. Satırlar [etiket, değer, etiket, değer] hücrelerinden oluşur; okuyucu etiketi
tanıyıp yanındaki hücrenin metnini alır. İmza ve kaşe, ilgili kutudaki görsel/çizim
nesnelerinden anlaşılır.

Taranmış belgelerde ve fotoğraflarda metin katmanı yoktur; bunlar `ScannedDocumentError`
ile bildirilir ve otomatik okuyucu tarafından tarama okuyucusuna (varsayılan PaddleOCR) yönlendirilir.
"""
import io
import re
from typing import TYPE_CHECKING, Any

import pdfplumber
from pdfplumber.page import Page
from pdfplumber.table import Table

from .base import DocumentReader, ReaderError, ScannedDocumentError
from .ek16 import Ek16Data
from .form_layout import (
    APPROVAL_MARKER,
    SECTION_LABELS,
    SECTION_MARKERS,
    STAMP_LABEL,
    Bbox,
    Ek16Layout,
    advisor_text_written,
    approval_date_text,
    expected_fields,
    label_key,
    split_combined_cells,
)
from .parsing import normalize_tr

if TYPE_CHECKING:
    from documents.models import Document

__all__ = ["PdfFormReader", "label_key", "page_layout"]

SCAN_MESSAGE = "Belgede okunabilir metin katmanı bulunamadı (taranmış belge veya fotoğraf)."
NOT_EK16_MESSAGE = "Yüklenen belge Ek-16 Staj Kabul Formu değil. Sistem yalnızca Ek-16 işler."
UNSUPPORTED_MESSAGE = "PDF form okuyucu yalnızca PDF dosyalarını okuyabilir."
LAYOUT_MESSAGE = "Formun tablo yapısı tanınamadı. Lütfen değiştirilmemiş Ek-16 şablonunu kullanın."


class PdfFormReader(DocumentReader):
    name = "pdf"

    def _extract(self, content: bytes, document: "Document") -> Ek16Data:
        if not document.original_filename.lower().endswith(".pdf"):
            raise ReaderError(UNSUPPORTED_MESSAGE)
        try:
            pdf = pdfplumber.open(io.BytesIO(content))
        except Exception as exc:  # pdfminer bozuk dosyada farklı hata türleri fırlatabiliyor
            raise ReaderError("Belge PDF olarak açılamadı; dosya bozuk olabilir.") from exc
        with pdf:
            if not pdf.pages:
                raise ReaderError("Belgede sayfa bulunamadı.")
            return _Ek16Page(pdf.pages[0]).read()


def page_layout(page: Page) -> Ek16Layout:
    """Boş şablon sayfasından hücre konumlarını çıkarır (OCR okuyucunun şablonu)."""
    return _Ek16Page(page).layout()


class _Ek16Page:
    """Tek bir Ek-16 sayfasını okur. Sayfa nesnesi ve yardımcı metotlar dışarıya açık değildir."""

    SCAN_IMAGE_RATIO = 0.5  # sayfanın yarısından büyük görsel = taranmış sayfa

    def __init__(self, page: Page) -> None:
        self._page = page

    def read(self) -> Ek16Data:
        self._ensure_readable_ek16()
        layout = self.layout()
        raw = {
            field_name: self._text(cell, by_position=field_name == "health_status")
            for field_name, cell in layout.field_cells.items()
        }
        raw = split_combined_cells(raw)
        raw["student_approval_date"] = approval_date_text(self._text(layout.approval_box))

        data = Ek16Data.from_raw(raw)
        data.has_company_stamp = self._has_graphics(layout.stamp_region)
        data.has_student_signature = self._has_graphics(layout.approval_box)
        data.has_advisor_entry = advisor_text_written(self._text(layout.advisor_box)) or self._has_graphics(
            layout.advisor_box
        )
        return data

    def layout(self) -> Ek16Layout:
        sections = self._find_sections()
        cells: dict[str, Bbox] = {}
        for section, labels in SECTION_LABELS.items():
            cells |= self._pair_cells(sections[section], labels)
        approval_box, advisor_box = sections["approval"].rows[0].cells[:2]
        return Ek16Layout(
            page_size=(float(self._page.width), float(self._page.height)),
            field_cells=cells,
            stamp_region=self._stamp_region(sections["employer"]),
            approval_box=approval_box,
            advisor_box=advisor_box,
            health_boxes=self._health_boxes(),
        )

    # --- Belge kontrolü -------------------------------------------------------

    def _ensure_readable_ek16(self) -> None:
        text = self._page.extract_text() or ""
        if not text.strip() or self._looks_scanned():
            raise ScannedDocumentError(SCAN_MESSAGE)
        normalized = normalize_tr(text)
        if "ek-16" not in normalized.replace(" ", "") or "staj kabul formu" not in normalized:
            raise ReaderError(NOT_EK16_MESSAGE)

    def _looks_scanned(self) -> bool:
        page_area = float(self._page.width * self._page.height)
        return any(
            (img["x1"] - img["x0"]) * (img["bottom"] - img["top"]) > page_area * self.SCAN_IMAGE_RATIO
            for img in self._page.images
        )

    def _find_sections(self) -> dict[str, Table]:
        sections: dict[str, Table] = {}
        for table in self._page.find_tables():
            keys = {label_key(self._text(cell)) for row in table.rows for cell in row.cells if cell}
            for section, marker in SECTION_MARKERS.items():
                if marker in keys:
                    sections[section] = table
            first_cell = table.rows[0].cells[0] if table.rows and table.rows[0].cells else None
            if first_cell and APPROVAL_MARKER in normalize_tr(self._text(first_cell)):
                sections["approval"] = table
        if len(sections) != 4:
            raise ReaderError(LAYOUT_MESSAGE)
        return sections

    # --- Hücre konumları --------------------------------------------------------

    def _pair_cells(self, table: Table, labels: dict[str, str]) -> dict[str, Bbox]:
        """[etiket, değer, etiket, değer] satırlarında her alanın değer hücresi."""
        cells: dict[str, Bbox] = {}
        for row in table.rows:
            row_cells = row.cells
            for index in range(0, len(row_cells), 2):
                label_cell = row_cells[index]
                value_cell = row_cells[index + 1] if index + 1 < len(row_cells) else None
                if label_cell is None or value_cell is None:
                    continue
                field_name = labels.get(label_key(self._text(label_cell)))
                if field_name:
                    cells[field_name] = value_cell
        if cells.keys() != expected_fields(labels):
            raise ReaderError(LAYOUT_MESSAGE)  # bir etiket bulunamadı: şablon değiştirilmiş
        return cells

    def _stamp_region(self, employer: Table) -> Bbox:
        """'İmza / Kaşe' hücresinden tablonun sağ alt köşesine kadar olan alan."""
        for row in employer.rows:
            for cell in row.cells:
                if cell and label_key(self._text(cell)) == STAMP_LABEL:
                    return (cell[0], cell[1], employer.bbox[2], employer.bbox[3])
        raise ReaderError(LAYOUT_MESSAGE)

    def _health_boxes(self) -> dict[int, Bbox]:
        """'1-☐' ... '6-☐' kutucuklarının konumu (yanına konan işaret de kutuya dahil edilir)."""
        boxes: dict[int, Bbox] = {}
        for word in self._page.extract_words():
            match = re.fullmatch(r"([1-6])-☐", word["text"])
            if match:
                boxes[int(match.group(1))] = (word["x0"], word["top"], word["x1"], word["bottom"])
        return boxes

    # --- Hücre okuma ------------------------------------------------------------

    def _text(self, bbox: Bbox, by_position: bool = False) -> str:
        x0, top, x1, bottom = bbox
        inset = (x0 + 1, top + 1, x1 - 1, bottom - 1)
        # Word boş hücrelere bir boşluk karakteri koyar; konuma göre sıralama bu boşluğu
        # yazılan metnin içine sokar ("1 0000000146"). Varsayılan olarak PDF'teki yazım sırası kullanılır.
        # Onay kutularında kutunun yanına yazılan işaret ancak konuma göre aynı satıra düşer.
        return self._page.crop(inset).extract_text(use_text_flow=not by_position) or ""

    def _has_graphics(self, bbox: Bbox) -> bool:
        """Kutuda görsel (taranmış imza/kaşe) ya da serbest çizim (ıslak/dijital imza) var mı."""
        x0, top, x1, bottom = bbox

        def overlaps(obj: dict[str, Any]) -> bool:
            return obj["x0"] < x1 and obj["x1"] > x0 and obj["top"] < bottom and obj["bottom"] > top

        return any(overlaps(obj) for obj in [*self._page.images, *self._page.curves])
