"""Ek-17 (Staj Başvuru Listesi) üretimi.

Ek-17, fakültenin MF-OGR-EK-17 Excel şablonudur (exports/templates/ek17_sablon.xlsx): bir bölümün
bir öğretim yılındaki staj başvurularını satır satır listeler. Yalnızca "Tamamlandı" statüsündeki
Ek-16 belgelerinden üretilir.

Çıktı şablonun aslıyla aynı olmalıdır. openpyxl ile açıp kaydetmek şablondaki çizimleri (başlıktaki
"T.C. No / Uyruğu" çizgisi), zengin metni (dipnottaki kalın "E"), yazıcı ayarlarını ve boş "Sayfa2"yi
siler. Bu yüzden xlsx paketi (ZIP içindeki XML dosyaları) doğrudan doldurulur: yalnızca veri
hücrelerine değer yazılır, geri kalan her parça şablondan bayt bayt aynen kopyalanır.

  * Her bölüm ayrı bir çalışma sayfasıdır (şablon sayfası, çizimi ve yazıcı ayarıyla kopyalanır).
  * Şablonda 17 satır vardır; daha fazla öğrenci varsa 17. satır kopyalanır, alt bilgi aşağı kaydırılır.
  * Şablonun satır yükseklikleri tek satırlıktır. Dar sütunlara (ör. 11 haneli kimlik no, tarihler) sığmayan
    değerler için şablon stilinin "sığdırmak için küçült" seçeneği açılmış bir kopyası kullanılır; şablonun
    ilk veri satırındaki gibi E-M sütunları ortalanır. Kenarlık ve yazı tipi şablondakiyle aynıdır.
  * "Devam Etmediği Günler": staj aralığında öğrencinin çalışmadığı hafta günleri ve iş gününe denk gelen
    resmî tatiller (sütun dar olduğu için kısaltılmış: "Cmt, Paz; tatil 15.07").
"""
import io
import re
import zipfile
from abc import ABC, abstractmethod
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar

from django.db.models import QuerySet
from django.utils import timezone
from lxml import etree

from documents.models import Document
from documents.services.internship_plan import MONDAY_TO_FRIDAY, HolidayCalendar
from documents.workflow import DocumentStatus
from readers.parsing import is_turkish_nationality

TEMPLATE = Path(__file__).resolve().parent / "templates" / "ek17_sablon.xlsx"
WEEKDAY_SHORT = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")


def completed_documents() -> QuerySet[Document]:
    return Document.objects.filter(status=DocumentStatus.COMPLETED).select_related("student")


class Ek17Exporter(ABC):
    content_type: ClassVar[str]
    file_extension: ClassVar[str]

    @abstractmethod
    def export(self, documents: QuerySet[Document] | list[Document], prepared_by: str = "") -> bytes:
        """Tamamlanmış belgelerden Ek-17 dosyasının içeriğini üretir."""


def upper_tr(text: str) -> str:
    return text.replace("i", "İ").replace("ı", "I").upper()


def absent_days(document: Document, calendar: HolidayCalendar) -> str:
    """Staj aralığında öğrencinin gitmediği günler: seçmediği hafta günleri + iş gününe denk gelen tatiller."""
    data = document.extracted_data
    if not data.get("start_date") or not data.get("end_date"):
        return ""
    start, end = date.fromisoformat(data["start_date"]), date.fromisoformat(data["end_date"])
    if end < start:
        return ""
    weekdays = frozenset(document.plan_weekdays) or (
        frozenset(range(7)) if data.get("works_weekend") else MONDAY_TO_FRIDAY
    )
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    present = {day.weekday() for day in days}
    off = [WEEKDAY_SHORT[weekday] for weekday in range(7) if weekday not in weekdays and weekday in present]
    holidays = [day.strftime("%d.%m") for day in days if day.weekday() in weekdays and calendar.is_holiday(day)]
    parts = [", ".join(off)] if off else []
    if holidays:
        parts.append("tatil " + ", ".join(holidays))
    return "; ".join(parts)


# --- xlsx paketi -----------------------------------------------------------------

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
DOC_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
VT_NS = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
XR_UID = "{http://schemas.microsoft.com/office/spreadsheetml/2014/revision}uid"
WORKSHEET_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
DRAWING_TYPE = "application/vnd.openxmlformats-officedocument.drawing+xml"
EXCEL_EPOCH = date(1899, 12, 30)


def _m(tag: str) -> str:
    return f"{{{MAIN_NS}}}{tag}"


def _xml(element: etree._Element) -> bytes:
    return etree.tostring(element, xml_declaration=True, encoding="UTF-8", standalone=True)


def _split_ref(ref: str) -> tuple[str, int]:
    match = re.fullmatch(r"([A-Z]+)(\d+)", ref)
    if not match:
        raise ValueError(f"Geçersiz hücre başvurusu: {ref}")
    return match.group(1), int(match.group(2))


def _column_index(letters: str) -> int:
    index = 0
    for ch in letters:
        index = index * 26 + ord(ch) - 64
    return index


class _Package:
    """xlsx dosyasının parçaları (yol -> bayt); parça sırası korunur."""

    def __init__(self, path: Path) -> None:
        with zipfile.ZipFile(path) as archive:
            self.parts: dict[str, bytes] = {info.filename: archive.read(info) for info in archive.infolist()}

    def tree(self, name: str) -> etree._Element:
        return etree.fromstring(self.parts[name])

    def put(self, name: str, element: etree._Element) -> None:
        self.parts[name] = _xml(element)

    def free_name(self, pattern: str) -> str:
        """pattern içindeki {} yerine kullanılmayan en küçük numarayı koyar."""
        number = 1
        while pattern.format(number) in self.parts:
            number += 1
        return pattern.format(number)

    def to_bytes(self) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, content in self.parts.items():
                archive.writestr(name, content)
        return out.getvalue()


def _rels_path(part: str) -> str:
    path = PurePosixPath(part)
    return str(path.parent / "_rels" / f"{path.name}.rels")


def _resolve(part: str, target: str) -> str:
    """İlişki hedefini (ör. ../drawings/drawing1.xml) paket içi yola çevirir."""
    parts: list[str] = []
    for piece in (str(PurePosixPath(part).parent) + "/" + target).split("/"):
        if piece == "..":
            parts.pop()
        elif piece and piece != ".":
            parts.append(piece)
    return "/".join(parts)


class _Styles:
    """Şablon stillerinin hizalaması değiştirilmiş kopyalarını styles.xml'e ekler (kenarlık/yazı tipi aynı kalır)."""

    def __init__(self, package: _Package) -> None:
        self._package = package
        self._root = package.tree("xl/styles.xml")
        self._cell_xfs = self._root.find(_m("cellXfs"))
        self._fonts = self._root.find(_m("fonts"))
        self._cache: dict[tuple, int] = {}
        self._font_cache: dict[tuple[int, float], int] = {}

    def variant(self, base: int, num_fmt: int | None = None, font_size: float | None = None, **alignment: str) -> int:
        key = (base, num_fmt, font_size, tuple(sorted(alignment.items())))
        if key not in self._cache:
            xf = deepcopy(self._cell_xfs[base])
            if num_fmt is not None:
                xf.set("numFmtId", str(num_fmt))
                xf.set("applyNumberFormat", "1")
            if font_size is not None:
                xf.set("fontId", str(self._font(int(xf.get("fontId", "0")), font_size)))
                xf.set("applyFont", "1")
            align = xf.find(_m("alignment"))
            if align is None:
                align = etree.SubElement(xf, _m("alignment"))
            for name, value in alignment.items():
                align.set(name, value)
            if alignment.get("shrinkToFit") == "1":
                align.attrib.pop("wrapText", None)  # Excel kaydırma açıkken küçültmeyi yok sayar
            xf.set("applyAlignment", "1")
            self._cell_xfs.append(xf)
            self._cell_xfs.set("count", str(len(self._cell_xfs)))
            self._cache[key] = len(self._cell_xfs) - 1
        return self._cache[key]

    def _font(self, base: int, size: float) -> int:
        if (base, size) not in self._font_cache:
            font = deepcopy(self._fonts[base])
            font.find(_m("sz")).set("val", f"{size:g}")
            self._fonts.append(font)
            self._fonts.set("count", str(len(self._fonts)))
            self._font_cache[(base, size)] = len(self._fonts) - 1
        return self._font_cache[(base, size)]

    def save(self) -> None:
        self._package.put("xl/styles.xml", self._root)


class _Sheet:
    """Tek çalışma sayfasının XML'i üzerinde hücre yazma ve satır ekleme."""

    def __init__(self, root: etree._Element) -> None:
        self.root = root
        self._data = root.find(_m("sheetData"))

    def row(self, number: int) -> etree._Element:
        for row in self._data:
            if int(row.get("r")) == number:
                return row
            if int(row.get("r")) > number:
                new = etree.Element(_m("row"), r=str(number))
                row.addprevious(new)
                return new
        return etree.SubElement(self._data, _m("row"), r=str(number))

    def cell(self, ref: str) -> etree._Element:
        letters, number = _split_ref(ref)
        row = self.row(number)
        for cell in row:
            existing = _column_index(_split_ref(cell.get("r"))[0])
            if existing == _column_index(letters):
                return cell
            if existing > _column_index(letters):
                new = etree.Element(_m("c"), r=ref)
                cell.addprevious(new)
                return new
        return etree.SubElement(row, _m("c"), r=ref)

    def style(self, ref: str) -> int:
        return int(self.cell(ref).get("s", "0"))

    def set(self, ref: str, value: Any, style: int | None = None) -> None:
        cell = self.cell(ref)
        for child in list(cell):
            cell.remove(child)
        cell.attrib.pop("t", None)
        if style is not None:
            cell.set("s", str(style))
        if value is None or value == "":
            return
        if isinstance(value, date):
            value = (value - EXCEL_EPOCH).days  # Excel tarih seri numarası; biçimi şablonun stili verir
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            etree.SubElement(cell, _m("v")).text = str(value)
            return
        cell.set("t", "inlineStr")
        text = etree.SubElement(etree.SubElement(cell, _m("is")), _m("t"))
        text.text = str(value)
        text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")

    def set_height(self, number: int, points: float) -> None:
        row = self.row(number)
        row.set("ht", str(points))
        row.set("customHeight", "1")

    def insert_rows_after(self, source: int, count: int) -> None:
        """source satırını count kez kopyalayıp altına ekler; alttaki satırları ve birleşik hücreleri kaydırır."""
        for row in self._data:
            number = int(row.get("r"))
            if number > source:
                self._renumber(row, number + count)
        template = self.row(source)
        anchor = template
        for offset in range(1, count + 1):
            clone = deepcopy(template)
            self._renumber(clone, source + offset)
            anchor.addnext(clone)
            anchor = clone
        merges = self.root.find(_m("mergeCells"))
        for merge in merges if merges is not None else []:
            merge.set("ref", ":".join(self._shift(ref, source, count) for ref in merge.get("ref").split(":")))
        dimension = self.root.find(_m("dimension"))
        if dimension is not None:
            dimension.set("ref", ":".join(self._shift(ref, source, count) for ref in dimension.get("ref").split(":")))

    @staticmethod
    def _renumber(row: etree._Element, number: int) -> None:
        row.set("r", str(number))
        for cell in row:
            cell.set("r", f"{_split_ref(cell.get('r'))[0]}{number}")

    @staticmethod
    def _shift(ref: str, after: int, count: int) -> str:
        letters, number = _split_ref(ref)
        return f"{letters}{number + count if number > after else number}"


class Ek17ExcelExporter(Ek17Exporter):
    content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    file_extension = "xlsx"

    FIRST_ROW = 6
    TEMPLATE_ROWS = 17
    FOOTER_DATE_ROW = 27  # şablonda "Tarih :" satırı; "Adı-Soyadı:" iki altında
    ROW_HEIGHT = 12.6  # şablonun veri satırı yüksekliği (punto)
    CENTERED = "EFGHIJKLM"  # şablonun ilk veri satırında ortalanmış sütunlar
    SHRINK = "CDEHI"  # dar sütunlar: taşan kısa değer (ad, 11 haneli no, tarih) küçültülerek sığdırılır
    NUMBER = "GJ"  # şablonun G sütunu yanlışlıkla tarih biçimli; sayı "01.01.1900" görünmesin
    # Uzun metin: 9 punto ve satır içinde kaydırma; satır yüksekliği metne göre artar.
    # Değer: 9 puntoda bir satıra sığan yaklaşık karakter sayısı (sütun genişliğinden).
    WRAP = {"K": 9, "M": 30}
    WRAP_FONT = 9
    WRAP_LINE = 12.0  # 9 puntoluk bir satırın yüksekliği (punto)

    def __init__(self, template: Path = TEMPLATE, calendar: HolidayCalendar | None = None, today: date | None = None) -> None:
        self._template = template
        self._calendar = calendar or HolidayCalendar.from_settings()
        self._today = today

    def export(self, documents: QuerySet[Document] | list[Document], prepared_by: str = "") -> bytes:
        documents = list(documents)
        if not documents:
            raise ValueError("Ek-17 için en az bir tamamlanmış belge gerekli.")
        if any(doc.status != DocumentStatus.COMPLETED for doc in documents):
            raise ValueError("Ek-17 yalnızca Tamamlandı statüsündeki belgelerden üretilir.")

        groups: dict[str, list[Document]] = defaultdict(list)
        for document in sorted(documents, key=lambda d: (d.student.department, d.student.last_name, d.student.first_name)):
            groups[document.student.department].append(document)

        package = _Package(self._template)
        styles = _Styles(package)
        workbook = package.tree("xl/workbook.xml")
        workbook_rels = package.tree("xl/_rels/workbook.xml.rels")
        sheets = workbook.find(_m("sheets"))
        first = sheets[0]
        first_path = _resolve("xl/workbook.xml", self._target(workbook_rels, first.get(f"{{{DOC_REL_NS}}}id")))
        template_xml = package.parts[first_path]

        titles = self._sheet_titles(list(groups), keep=first.get("name"))
        previous = first
        for index, (department, group) in enumerate(groups.items()):
            sheet = _Sheet(etree.fromstring(template_xml))
            self._fill(sheet, styles, department, group, prepared_by)
            if index == 0:
                package.put(first_path, sheet.root)
                first.set("name", titles[0])
                continue
            for view in sheet.root.iter(_m("sheetView")):
                view.attrib.pop("tabSelected", None)
            sheet.root.attrib.pop(XR_UID, None)
            previous = self._add_sheet(package, workbook, workbook_rels, previous, first_path, sheet.root, titles[index])

        styles.save()
        package.put("xl/workbook.xml", workbook)
        for sheet in sheets:
            self._fit_to_page_width(package, _resolve("xl/workbook.xml", self._target(workbook_rels, sheet.get(f"{{{DOC_REL_NS}}}id"))))
        package.put("xl/_rels/workbook.xml.rels", workbook_rels)
        self._update_app_titles(package, [sheet.get("name") for sheet in sheets])
        return package.to_bytes()

    # --- Sayfa doldurma -----------------------------------------------------------

    def _fill(self, sheet: _Sheet, styles: _Styles, department: str, documents: list[Document], prepared_by: str) -> None:
        name = upper_tr(department)
        sheet.set("B2", f"KOCAELİ ÜNİVERSİTESİ {name}{'' if name.endswith('BÖLÜMÜ') else ' BÖLÜMÜ'}")
        years = sorted({_academic_year(doc) for doc in documents if _academic_year(doc)})
        sheet.set("B3", f"{' / '.join(years) or '……-……'}   EĞİTİM ÖĞRETİM DÖNEMİ STAJ BAŞVURU LİSTESİ   ")

        extra = max(0, len(documents) - self.TEMPLATE_ROWS)
        last_template_row = self.FIRST_ROW + self.TEMPLATE_ROWS - 1
        if extra:
            sheet.insert_rows_after(last_template_row, extra)
            for offset in range(extra):
                sheet.set(f"B{last_template_row + 1 + offset}", self.TEMPLATE_ROWS + 1 + offset)
        for offset, document in enumerate(documents):
            self._fill_row(sheet, styles, self.FIRST_ROW + offset, document)

        today = self._today or timezone.localdate()
        footer = self.FOOTER_DATE_ROW + extra
        sheet.set(f"C{footer}", f"Tarih : {today.strftime('%d.%m.%Y')}")
        if prepared_by:
            sheet.set(f"C{footer + 2}", f"Adı-Soyadı: {prepared_by}")

    def _fill_row(self, sheet: _Sheet, styles: _Styles, row: int, document: Document) -> None:
        data: dict[str, Any] = document.extracted_data
        student = document.student
        nationality = data.get("nationality") or student.nationality or "T.C."
        national_id = str(data.get("national_id") or student.national_id or "")
        foreign = not is_turkish_nationality(nationality)
        values = {
            "C": student.first_name,
            "D": student.last_name,
            # Dipnot (*): 99 ile başlayan numaralarda uyruk da yazılır; başlıktaki gibi numaranın altına.
            "E": f"{national_id}\n{nationality}" if foreign else national_id,
            # Ek-16'da yoksa (ör. eski okuyucuyla okunmuş belge) öğrenci veri setindeki değer kullanılır.
            "F": _as_date(data.get("birth_date")) or student.birth_date,
            "G": _first_present(_as_number(data.get("health_status")), student.health_status),
            "H": _as_date(data.get("start_date")),
            "I": _as_date(data.get("end_date")),
            "J": _as_number(data.get("work_days")),
            "K": absent_days(document, self._calendar),
            "L": "E" if data.get("is_abroad") else "H",
            "M": " - ".join(part for part in (data.get("company_name"), data.get("company_address")) if part),
        }
        lines = 1
        for column, value in values.items():
            ref = f"{column}{row}"
            options: dict[str, Any] = {}
            if column in self.CENTERED:
                options["horizontal"] = "center"
            if column in self.NUMBER:
                options["num_fmt"] = 0
            if column == "E" and foreign:
                options |= {"wrapText": "1", "font_size": self.WRAP_FONT}
                lines = max(lines, 2)
            elif column in self.WRAP:
                options |= {"wrapText": "1", "font_size": self.WRAP_FONT, "vertical": "center"}
                lines = max(lines, _line_count(str(value or ""), self.WRAP[column]))
            elif column in self.SHRINK:
                options["shrinkToFit"] = "1"
            style = styles.variant(sheet.style(ref), **options) if options else None
            sheet.set(ref, value, style)
        if lines > 1:
            sheet.set_height(row, max(self.ROW_HEIGHT, lines * self.WRAP_LINE + 1))

    # --- Paket işlemleri ----------------------------------------------------------

    @staticmethod
    def _target(rels: etree._Element, rel_id: str) -> str:
        for rel in rels:
            if rel.get("Id") == rel_id:
                return rel.get("Target")
        raise ValueError(f"Şablonda {rel_id} ilişkisi yok.")

    @staticmethod
    def _sheet_titles(departments: list[str], keep: str) -> list[str]:
        """Tek bölümde şablonun sayfa adı korunur; birden fazla bölümde sayfa adı bölüm adıdır."""
        if len(departments) == 1:
            return [keep]
        titles: list[str] = []
        for index, department in enumerate(departments):
            base = "".join(ch for ch in department if ch not in "[]:*?/\\")[:28].strip() or f"Bolum {index + 1}"
            title, number = base, 2
            while title.lower() in {t.lower() for t in titles} or title.lower() == "sayfa2":
                title, number = f"{base[:26]} {number}", number + 1
            titles.append(title)
        return titles

    def _add_sheet(
        self,
        package: _Package,
        workbook: etree._Element,
        workbook_rels: etree._Element,
        previous: etree._Element,
        template_path: str,
        root: etree._Element,
        title: str,
    ) -> etree._Element:
        """Şablon sayfasının kopyasını (çizim ve yazıcı ayarı kopyalarıyla) çalışma kitabına ekler."""
        path = package.free_name("xl/worksheets/sheet{}.xml")
        package.put(path, root)
        content_types = package.tree("[Content_Types].xml")
        etree.SubElement(content_types, f"{{{CONTENT_TYPES_NS}}}Override", PartName=f"/{path}", ContentType=WORKSHEET_TYPE)

        template_rels = _rels_path(template_path)
        if template_rels in package.parts:
            rels = package.tree(template_rels)
            for rel in rels:
                source = _resolve(template_path, rel.get("Target"))
                stem, suffix = re.fullmatch(r"(.*?)\d*(\.\w+)", source).groups()
                copy_path = package.free_name(stem + "{}" + suffix)
                package.parts[copy_path] = package.parts[source]
                rel.set("Target", f"../{PurePosixPath(copy_path).relative_to('xl')}")
                if rel.get("Type").endswith("/drawing"):
                    etree.SubElement(content_types, f"{{{CONTENT_TYPES_NS}}}Override", PartName=f"/{copy_path}", ContentType=DRAWING_TYPE)
            package.put(_rels_path(path), rels)
        package.put("[Content_Types].xml", content_types)

        rel_ids = {rel.get("Id") for rel in workbook_rels}
        rel_id = next(f"rId{n}" for n in range(1, 10_000) if f"rId{n}" not in rel_ids)
        etree.SubElement(
            workbook_rels,
            f"{{{PKG_REL_NS}}}Relationship",
            Id=rel_id,
            Type=f"{DOC_REL_NS}/worksheet",
            Target=path.removeprefix("xl/"),
        )
        sheets = workbook.find(_m("sheets"))
        sheet_id = max(int(sheet.get("sheetId")) for sheet in sheets) + 1
        element = etree.Element(_m("sheet"), name=title, sheetId=str(sheet_id))
        element.set(f"{{{DOC_REL_NS}}}id", rel_id)
        previous.addnext(element)
        return element

    @staticmethod
    def _fit_to_page_width(package: _Package, path: str) -> None:
        """Yazdırırken sayfa tek sayfa genişliğine sığdırılır: şablon olduğu gibi basılınca "İşletme
        Adı-Adresi" sütunu ayrı bir sayfaya düşüyor. Yalnızca yazdırma ayarı; hücreler değişmez."""
        root = package.tree(path)
        page_setup = root.find(_m("pageSetup"))
        if page_setup is None or root.find(_m("sheetData")) is None or not len(root.find(_m("sheetData"))):
            return
        page_setup.set("fitToWidth", "1")
        page_setup.set("fitToHeight", "0")
        properties = root.find(_m("sheetPr"))
        if properties is None:
            properties = etree.Element(_m("sheetPr"))
            root.insert(0, properties)
        setup = properties.find(_m("pageSetUpPr"))
        if setup is None:
            setup = etree.Element(_m("pageSetUpPr"))
            outline = properties.find(_m("outlinePr"))
            (outline.addnext(setup) if outline is not None else properties.append(setup))
        setup.set("fitToPage", "1")
        package.put(path, root)

    @staticmethod
    def _update_app_titles(package: _Package, titles: list[str]) -> None:
        """docProps/app.xml'deki sayfa adı listesini günceller (Excel'in dosya özelliklerinde görünür)."""
        if "docProps/app.xml" not in package.parts:
            return
        root = package.tree("docProps/app.xml")
        vectors = root.findall(f".//{{{VT_NS}}}vector")
        if len(vectors) != 2:
            return
        heading, parts = vectors
        counts = heading.findall(f"{{{VT_NS}}}variant/{{{VT_NS}}}i4")
        if counts:
            counts[0].text = str(len(titles))
        for child in list(parts):
            parts.remove(child)
        for title in titles:
            etree.SubElement(parts, f"{{{VT_NS}}}lpstr").text = title
        parts.set("size", str(len(titles)))
        package.put("docProps/app.xml", root)


def _as_date(value: str | None) -> date | None:
    return date.fromisoformat(value[:10]) if value else None


def _line_count(text: str, width: int) -> int:
    """Metnin, satıra en fazla width karakter sığarken kelime kaydırmayla kaç satır tuttuğu."""
    lines, current = 0, 0
    for paragraph in text.split("\n"):
        lines, current = lines + 1, 0
        for word in paragraph.split():
            if current and current + 1 + len(word) > width:
                lines, current = lines + 1, 0
            current += len(word) + (1 if current else 0)
            while current > width:  # tek başına sığmayan uzun kelime
                lines, current = lines + 1, current - width
    return max(lines, 1)


def _first_present(*values: Any) -> Any:
    return next((value for value in values if value not in (None, "")), None)


def _as_number(value: Any) -> Any:
    return int(value) if isinstance(value, str) and value.strip().isdigit() else value


def _academic_year(document: Document) -> str:
    text = document.extracted_data.get("academic_year") or document.student.submission_year or ""
    return text.split()[0] if text else ""


def ek17_filename(documents: list[Document]) -> str:
    departments = {doc.student.department for doc in documents}
    name = next(iter(departments)) if len(departments) == 1 else "Tum_Bolumler"
    safe = "".join(ch if ch.isalnum() else "_" for ch in name.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")))
    return f"Ek-17_{safe}_{timezone.localdate().strftime('%Y%m%d')}.xlsx"
