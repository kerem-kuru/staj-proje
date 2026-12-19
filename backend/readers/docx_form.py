"""Bilgisayarda doldurulmuş Ek-16'yı Word (.docx) dosyasının tablolarından okur.

Word şablonu PDF ile aynı dört tablodan oluşur; hücreler aynı etiket tablosuyla
(`form_layout`) eşleştirilir. Sağlık yardım statüsü Word'ün onay kutusu denetimleriyle
(☐/☒) işaretlenir. Kaşe ve imza, ilgili hücreye eklenmiş bir görselden anlaşılır.

Eski ikili Word biçimi (.doc) bir kütüphaneyle güvenilir biçimde okunamadığı için
kullanıcıdan .docx ya da PDF olarak kaydetmesi istenir. Word içine yalnızca taranmış
bir görüntü yapıştırılmışsa görüntü çıkarılıp OCR okuyucusuna verilir.
"""
import io
import zipfile
from typing import TYPE_CHECKING, Any

import docx
from docx.oxml.ns import qn
from docx.table import Table, _Cell

from .base import DocumentReader, ReaderError
from .ek16 import Ek16Data
from .form_layout import (
    APPROVAL_MARKER,
    SECTION_LABELS,
    SECTION_MARKERS,
    STAMP_LABEL,
    advisor_text_written,
    approval_date_text,
    expected_fields,
    label_key,
    split_combined_cells,
)
from .parsing import normalize_tr

if TYPE_CHECKING:
    from documents.models import Document

DOC_MESSAGE = (
    "Eski Word biçimi (.doc) otomatik okunamıyor. Belgeyi Word'de 'Farklı Kaydet' ile .docx ya da "
    "PDF olarak kaydedip yeniden yükleyin."
)
BROKEN_MESSAGE = "Word dosyası açılamadı; dosya bozuk olabilir."
NOT_EK16_MESSAGE = "Yüklenen Word belgesi Ek-16 Staj Kabul Formu değil. Sistem yalnızca Ek-16 işler."
DRAWING_TAGS = (qn("w:drawing"), qn("w:pict"))


class EmbeddedScanFound(Exception):
    """Word belgesi tablo içermiyor ama içinde taranmış sayfa görüntüsü var."""

    def __init__(self, image: bytes) -> None:
        super().__init__("Word içinde taranmış görüntü")
        self.image = image


class DocxFormReader(DocumentReader):
    name = "docx"

    def _extract(self, content: bytes, document: "Document") -> Ek16Data:
        filename = document.original_filename.lower()
        if filename.endswith(".doc"):
            raise ReaderError(DOC_MESSAGE)
        try:
            word = docx.Document(io.BytesIO(content))
        except Exception as exc:  # python-docx bozuk zip/xml için farklı hatalar fırlatır
            raise ReaderError(BROKEN_MESSAGE) from exc

        sections = _find_sections(word.tables)
        if len(sections) != 4:
            image = _largest_image(content)
            if image is not None and not word.tables:
                raise EmbeddedScanFound(image)
            raise ReaderError(NOT_EK16_MESSAGE)
        return _read_sections(sections)


def _find_sections(tables: list[Table]) -> dict[str, Table]:
    sections: dict[str, Table] = {}
    for table in tables:
        keys = {label_key(cell_text(cell)) for row in table.rows for cell in row.cells}
        for section, marker in SECTION_MARKERS.items():
            if marker in keys:
                sections[section] = table
        first = table.rows[0].cells[0] if table.rows else None
        if first is not None and APPROVAL_MARKER in normalize_tr(cell_text(first)):
            sections["approval"] = table
    return sections


def _read_sections(sections: dict[str, Table]) -> Ek16Data:
    raw: dict[str, str] = {}
    for section, labels in SECTION_LABELS.items():
        raw |= _read_pairs(sections[section], labels)
    raw = split_combined_cells(raw)

    approval_cells = sections["approval"].rows[0].cells
    approval_box, advisor_box = approval_cells[0], approval_cells[-1]
    raw["student_approval_date"] = approval_date_text(cell_text(approval_box))

    data = Ek16Data.from_raw(raw)
    data.has_company_stamp = any(_has_drawing(cell) for cell in _stamp_cells(sections["employer"]))
    data.has_student_signature = _has_drawing(approval_box)
    data.has_advisor_entry = advisor_text_written(cell_text(advisor_box)) or _has_drawing(advisor_box)
    return data


def _read_pairs(table: Table, labels: dict[str, str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for row in table.rows:
        cells = row.cells
        for index in range(0, len(cells) - 1, 2):
            field_name = labels.get(label_key(cell_text(cells[index])))
            if field_name and cells[index + 1]._tc is not cells[index]._tc:
                values[field_name] = cell_text(cells[index + 1])
    if values.keys() != expected_fields(labels):
        raise ReaderError("Word belgesindeki form tablosu tanınamadı. Lütfen değiştirilmemiş Ek-16 şablonunu kullanın.")
    return values


def _stamp_cells(employer: Table) -> list[_Cell]:
    """'İmza / Kaşe' etiketli hücreler ve tablonun sağ yarısı (kaşe buraya basılır)."""
    cells: list[_Cell] = []
    for row in employer.rows:
        row_cells = row.cells
        for index, cell in enumerate(row_cells):
            if label_key(cell_text(cell)) == STAMP_LABEL or index >= len(row_cells) // 2:
                cells.append(cell)
    return cells


def cell_text(cell: _Cell) -> str:
    """Hücre metni; python-docx'in atladığı içerik denetimleri (onay kutuları) dahil."""
    lines: list[str] = []
    for paragraph in cell._tc.iter(qn("w:p")):
        parts: list[str] = []
        for node in paragraph.iter():
            if node.tag == qn("w:t") and node.text:
                parts.append(node.text)
            elif node.tag == qn("w:tab"):
                parts.append(" ")
            elif node.tag == qn("w:br"):
                parts.append("\n")
        lines.append("".join(parts))
    return "\n".join(lines)


def _has_drawing(cell: _Cell) -> bool:
    return any(node.tag in DRAWING_TAGS for node in cell._tc.iter())


def _largest_image(content: bytes) -> bytes | None:
    """Word paketindeki (word/media) en büyük görüntü; taranmış sayfa yapıştırılmış belgeler için."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as package:
            media: list[Any] = [
                info for info in package.infolist()
                if info.filename.startswith("word/media/")
                and info.filename.lower().endswith((".png", ".jpg", ".jpeg"))
            ]
            if not media:
                return None
            biggest = max(media, key=lambda info: info.file_size)
            return package.read(biggest)
    except zipfile.BadZipFile:
        return None
