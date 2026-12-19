"""Ek-16 formunun yapısı: etiketler, hücre konumları ve birleşik hücrelerin ayrılması.

PDF (metin katmanlı), Word ve OCR okuyucuları formu aynı etiket tablosuyla tanır. Böylece
"hangi hücrede hangi bilgi var" kuralı tek yerde tutulur; okuyucular yalnızca hücrenin
içeriğini nasıl elde ettikleri konusunda ayrışır.
"""
import re
from dataclasses import dataclass

from .parsing import normalize_tr, split_contact, split_identity

Bbox = tuple[float, float, float, float]  # (x0, top, x1, bottom), PDF puanı cinsinden

# Normalize edilmiş etiket -> Ek16Data alanı ("_contact" e-posta/telefon olarak ikiye ayrılır,
# "national_id" hücresi kimlik numarası ile uyruğu birlikte içerir)
STUDENT_LABELS = {
    "t.c. kimlik no/uyruğu": "national_id",
    "bölümü": "department",
    "adı soyadı": "student_full_name",
    "daha önce yaptığı staj gün sayısı": "previous_internship_days",
    "doğum tarihi": "birth_date",
    "öğretim yılı": "academic_year",
    "öğrenci numarası": "student_number",
    "e-posta adresi/telefon no": "_contact",
    "ikametgah adresi": "home_address",
    "sağlık yardım statüsü": "health_status",
}
WORKPLACE_LABELS = {
    "adı": "company_name",
    "yurtdışı stajımı": "is_abroad",
    "hizmet alanı": "service_area",
    "staj başlama tarihi": "start_date",
    "telefon no": "company_phone",
    "staj bitiş tarihi": "end_date",
    "faks no": "company_fax",
    "fax no": "company_fax",  # şablonun eski sürümü
    "staj gün sayısı": "work_days",
    "e-posta adresi": "company_email",
    "hafta sonu çalışılıyor mu": "works_weekend",
    "web adresi": "company_website",
    "çalışan sayısı": "employee_count",
    "mühendis sayısı": "engineer_count",
    "ücret alıyor mu": "is_paid",
    "adres bilgisi": "company_address",
}
EMPLOYER_LABELS = {
    "adı soyadı": "supervisor_name",
    "görev/unvanı": "supervisor_title",
    "e-posta adresi": "supervisor_email",
    "telefon no": "supervisor_phone",
}
STAMP_LABEL = "imza/kaşe"
APPROVAL_MARKER = "belge üzerindeki bilgilerin"
SECTION_MARKERS = {"student": "öğrenci numarası", "workplace": "staj başlama tarihi", "employer": "görev/unvanı"}
SECTION_LABELS = {"student": STUDENT_LABELS, "workplace": WORKPLACE_LABELS, "employer": EMPLOYER_LABELS}


def label_key(text: str) -> str:
    """'Ücret Alıyor mu? (E / H) - (**)' -> 'ücret alıyor mu'"""
    first_line = text.split("\n")[0]
    first_line = re.sub(r"\(.*?\)", "", first_line)
    first_line = re.sub(r"\s*/\s*", "/", first_line)
    return normalize_tr(first_line).strip(" ?-:*")


def expected_fields(labels: dict[str, str]) -> set[str]:
    return set(labels.values())


def split_combined_cells(raw: dict[str, str]) -> dict[str, str]:
    """Birleşik hücreleri ('kimlik no / uyruk', 'e-posta / telefon') ayrı alanlara böler."""
    raw = dict(raw)
    email, phone = split_contact(raw.pop("_contact", ""))
    raw["student_email"], raw["student_phone"] = email or "", phone or ""
    national_id, nationality = split_identity(raw.pop("national_id", ""))
    raw["national_id"], raw["nationality"] = national_id or "", nationality or ""
    return raw


def approval_date_text(text: str) -> str:
    """Onay kutusunda 'Tarih:' sonrasındaki değer. Yazım sırasına göre tarih 'İmza:'dan
    önce ya da sonra gelebilir; tarih biçimli ifade varsa o, yoksa kalan metin alınır."""
    if "Tarih" not in text:
        return ""
    tail = re.sub(r"^\s*:?", "", text.rsplit("Tarih", 1)[1])
    tail = re.sub(r"İmza\s*:?", " ", tail)
    date_like = re.search(r"\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{2,4}", tail)
    return date_like.group(0).replace(" ", "") if date_like else tail.strip()


def advisor_text_written(text: str) -> bool:
    """Danışman kutusunda sabit etiketler dışında yazı var mı."""
    return bool(re.sub(r"(Adı|Soyadı|Tarih|İmza)\s*:", " ", text).strip())


@dataclass(frozen=True)
class Ek16Layout:
    """Boş Ek-16 şablonunda her bilginin bulunduğu kutu (sayfa koordinatlarında).

    OCR okuyucu taranan sayfayı şablona hizaladıktan sonra bu kutuları kırpar.
    """

    page_size: tuple[float, float]
    field_cells: dict[str, Bbox]  # "_contact" ve birleşik "national_id" hücreleri dahil
    stamp_region: Bbox
    approval_box: Bbox
    advisor_box: Bbox
    health_boxes: dict[int, Bbox]  # sağlık yardım statüsü seçenek kutucukları (1..6)
