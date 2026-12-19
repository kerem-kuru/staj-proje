"""Staj evrakı teslim Google Form'unda bulunması gereken sütunlar (sorular).

Şartnamede sütun listesi boş bırakıldığı için Ek-16'daki temel bilgilerden seçildi. Formdaki
soru başlıkları büyük/küçük harf, Türkçe karakter ve noktalama farkı gözetilmeden eşleştirilir;
her sütunun kabul edilen başka adları (`aliases`) vardır.
"""
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from readers.ocr.postprocess import fold


@dataclass(frozen=True)
class FormColumn:
    key: str
    title: str  # formda önerilen soru başlığı
    aliases: tuple[str, ...]
    value: Callable[[dict[str, Any], Any], str | date | None]


def _data(field: str) -> Callable[[dict[str, Any], Any], Any]:
    return lambda data, student: data.get(field)


def _date(field: str) -> Callable[[dict[str, Any], Any], date | None]:
    def read(data: dict[str, Any], student: Any) -> date | None:
        value = data.get(field)
        return date.fromisoformat(value) if value else None

    return read


FORM_COLUMNS: tuple[FormColumn, ...] = (
    FormColumn("student_number", "Öğrenci Numarası", ("öğrenci numarası", "öğrenci no", "okul numarası"),
               lambda data, student: student.student_number),
    FormColumn("full_name", "Adı Soyadı", ("adı soyadı", "ad soyad", "öğrenci adı soyadı", "isim soyisim"),
               lambda data, student: student.full_name),
    FormColumn("national_id", "T.C. Kimlik No", ("t.c. kimlik no", "tc kimlik no", "kimlik no", "kimlik numarası"),
               _data("national_id")),
    FormColumn("department", "Bölümü", ("bölümü", "bölüm"), lambda data, student: student.department),
    FormColumn("email", "E-posta Adresi", ("e-posta", "eposta", "e-mail", "mail"), _data("student_email")),
    FormColumn("phone", "Telefon No", ("telefon", "telefon no", "cep telefonu"), _data("student_phone")),
    FormColumn("company", "Staj Yeri Adı", ("staj yeri", "staj yapılan yer", "staj yapılan yerin", "staj yerinin", "firma", "kurum", "işletme"),
               _data("company_name")),
    FormColumn("start_date", "Staj Başlama Tarihi", ("başlama tarihi", "başlangıç tarihi"), _date("start_date")),
    FormColumn("end_date", "Staj Bitiş Tarihi", ("bitiş tarihi",), _date("end_date")),
    FormColumn("work_days", "Staj Gün Sayısı", ("gün sayısı", "staj süresi"),
               lambda data, student: str(data["work_days"]) if data.get("work_days") is not None else None),
    FormColumn("academic_year", "Öğretim Yılı", ("öğretim yılı", "dönem", "yarıyıl"), _data("academic_year")),
)


def title_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", fold(text)).strip()


def match_column(title: str, taken: set[str]) -> FormColumn | None:
    """Soru başlığına uyan ilk boş sütun. Önce tam eşleşme, sonra 'başlık içinde geçiyor' aranır."""
    key = title_key(title)
    for exact in (True, False):
        for column in FORM_COLUMNS:
            if column.key in taken:
                continue
            for alias in (column.title, *column.aliases):
                alias_key = title_key(alias)
                if (key == alias_key) if exact else (f" {alias_key} " in f" {key} "):
                    return column
    return None
