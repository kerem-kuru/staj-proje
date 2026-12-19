"""Testler için Ek-16 Word şablonunu (readers/templates/ek16_bos.docx) doldurur."""
import io
from pathlib import Path

import docx
from docx.oxml.ns import qn
from PIL import Image

from readers.docx_form import _find_sections, cell_text
from readers.form_layout import SECTION_LABELS, label_key

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "ek16_bos.docx"
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"

VALUES = {
    "national_id": "10000000146 / T.C.",
    "department": "Bilgisayar Mühendisliği",
    "student_full_name": "Ayşe Yılmaz",
    "previous_internship_days": "0",
    "birth_date": "10.05.2004",
    "academic_year": "2026-2027 Bahar",
    "student_number": "220101001",
    "_contact": "ayse@ogrenci.edu.tr / +90 555 123 45 67",
    "home_address": "Umuttepe Mah., Yıldız Sok., No: 12, Daire: 3, İzmit/Kocaeli",
    "company_name": "Örnek Yazılım A.Ş.",
    "is_abroad": "H",
    "service_area": "Yazılım",
    "start_date": "14.06.2027",
    "company_phone": "+90 262 123 45 67",
    "end_date": "09.07.2027",
    "work_days": "20",
    "company_email": "ik@ornek.com.tr",
    "works_weekend": "H",
    "company_website": "ornek.com.tr",
    "employee_count": "45",
    "engineer_count": "12",
    "is_paid": "H",
    "company_address": "Yeşilova Mah., Teknopark Cad., No: 5, Daire: 1, Başiskele/Kocaeli",
    "supervisor_name": "Mehmet Öztürk",
    "supervisor_title": "Yazılım Müdürü",
    "supervisor_email": "mehmet@ornek.com.tr",
    "supervisor_phone": "+90 262 123 45 68",
}


def _png() -> io.BytesIO:
    stream = io.BytesIO()
    Image.new("RGB", (60, 40), (30, 60, 160)).save(stream, format="PNG")
    stream.seek(0)
    return stream


def build_docx(values: dict[str, str] = VALUES, health_option: int | None = 2, stamped: bool = True,
               student_signed: bool = False) -> bytes:
    document = docx.Document(TEMPLATE)
    sections = _find_sections(document.tables)
    for section, labels in SECTION_LABELS.items():
        for row in sections[section].rows:
            cells = row.cells
            for index in range(0, len(cells) - 1, 2):
                field = labels.get(label_key(cell_text(cells[index])))
                if field in values and cells[index + 1]._tc is not cells[index]._tc:
                    cells[index + 1].paragraphs[0].add_run(values[field])
    if health_option is not None:
        boxes = [node for node in document.element.body.iter(f"{{{W14}}}checkbox")]
        checkbox = boxes[health_option - 1]
        checkbox.find(f"{{{W14}}}checked").set(f"{{{W14}}}val", "1")
        sdt = checkbox.getparent().getparent()
        for text in sdt.iter(qn("w:t")):
            text.text = text.text.replace("☐", "☒")
    if stamped:
        stamp_cell = sections["employer"].rows[2].cells[3]
        stamp_cell.paragraphs[0].add_run().add_picture(_png())
    if student_signed:
        sections["approval"].rows[0].cells[0].paragraphs[-1].add_run().add_picture(_png())
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()
