"""Gemini tabanlı Ek-16 okuyucu: taranmış PDF, JPEG/PNG ve Word içine yapıştırılmış taramalar için.

Belge (PDF ya da görüntü) Gemini'nin `generateContent` REST ucuna olduğu gibi gönderilir; model formdaki
alanları, verilen JSON şemasına uyan ham metinler olarak döndürür. Ham metinler diğer okuyucularla aynı
ayrıştırıcılardan (`Ek16Data.from_raw`) geçer; yani tarih/sayı/E-H çevirisi ve denetim kuralları
belgenin nasıl okunduğundan bağımsız kalır.

Notlar:
  * Ek bağımlılık yoktur (urllib); anahtar `GEMINI_API_KEY` ortam değişkeninden okunur.
  * 429 (kota) ve 503 (yoğunluk) yanıtlarında kendiliğinden tekrar denenmez: ücretsiz katmanda her
    deneme günlük kotadan düşer. Bu geçici hatalar (zaman aşımı, bağlantı, eksik anahtar dahil)
    `ReaderUnavailableError` olarak bildirilir; öğrenci Gemini'yi seçtiyse belge PaddleOCR ile okunur
    (`fallback.FallbackScanReader`).
  * KVKK: belge içeriği Google'a gönderilir. Gerçek öğrenci verisiyle kullanmadan önce kurum onayı ve
    ücretli (verinin eğitimde kullanılmadığı) katman gerekir.
"""
import base64
import json
import socket
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Any

from django.conf import settings

from .base import DocumentReader, ReaderError, ReaderUnavailableError
from .ek16 import Ek16Data
from .parsing import split_identity

if TYPE_CHECKING:
    from documents.models import Document

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# Geçici durumlar: kota (429) ve sunucu tarafı yoğunluk/arıza (5xx). Belge başka okuyucuyla okunabilir.
TRANSIENT_HTTP_CODES = frozenset({429, 500, 502, 503, 504})
TIMEOUT_MESSAGE = "Gemini zamanında yanıt vermedi; belgeyi birkaç dakika sonra yeniden yükleyin."

MIME_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}

# Ek16Data alanı -> modele verilen açıklama. Hepsi ham metin olarak istenir. "_identity" birleşik hücredir;
# PDF okuyucusuyla aynı `split_identity` kuralıyla kimlik no ve uyruk olarak ayrılır.
TEXT_FIELDS: dict[str, str] = {
    "_identity": "'T.C. Kimlik No / Uyruğu' hücresinin tamamı, yazıldığı gibi (ör. '10000000146 / T.C.')",
    "department": "Bölümü",
    "student_full_name": "Öğrencinin adı soyadı",
    "previous_internship_days": "Daha önce yaptığı staj gün sayısı",
    "birth_date": "Doğum tarihi (GG.AA.YYYY)",
    "academic_year": "Öğretim yılı (ör. 2026-2027)",
    "student_number": "Öğrenci numarası",
    "student_email": "Öğrencinin e-posta adresi",
    "student_phone": "Öğrencinin telefon numarası (yazıldığı gibi)",
    "home_address": "İkametgâh adresi (tek satırda)",
    "health_status": "Sağlık yardım statüsünde işaretlenmiş seçeneğin numarası (1-6); işaret yoksa boş",
    "company_name": "Staj yapılan yerin adı",
    "is_abroad": "Yurtdışı stajı mı: E ya da H",
    "service_area": "Hizmet alanı",
    "start_date": "Staj başlama tarihi (GG.AA.YYYY)",
    "company_phone": "Staj yerinin telefon numarası",
    "end_date": "Staj bitiş tarihi (GG.AA.YYYY)",
    "company_fax": "Staj yerinin faks numarası",
    "work_days": "Staj gün sayısı",
    "company_email": "Staj yerinin e-posta adresi",
    "works_weekend": "Hafta sonu çalışılıyor mu: E ya da H",
    "company_website": "Staj yerinin web adresi",
    "employee_count": "Çalışan sayısı",
    "engineer_count": "Mühendis sayısı",
    "is_paid": "Ücret alıyor mu: E ya da H",
    "company_address": "Staj yerinin adres bilgisi (tek satırda)",
    "supervisor_name": "İşveren veya yetkilinin adı soyadı",
    "supervisor_title": "Yetkilinin görevi / unvanı",
    "supervisor_email": "Yetkilinin e-posta adresi",
    "supervisor_phone": "Yetkilinin telefon numarası",
    "student_approval_date": "'Öğrencinin onayı' bölümündeki tarih (GG.AA.YYYY)",
}
FLAG_FIELDS: dict[str, str] = {
    "has_company_stamp": "İşveren 'İmza/Kaşe' alanında kaşe ya da imza var mı",
    "has_student_signature": "'Öğrencinin onayı' bölümünde öğrenci imzası var mı",
    "has_advisor_entry": "'Staj danışmanı onayı' bölümüne herhangi bir şey yazılmış/imzalanmış mı",
}

PROMPT = """Bu belge Kocaeli Üniversitesi Mühendislik Fakültesi Staj Kabul Formu (Ek-16) olmalı.
Formun bilgisayarla ya da el yazısıyla doldurulmuş değer hücrelerini oku ve JSON olarak döndür.

Kurallar:
- Yalnızca formda gerçekten yazan değeri yaz; tahmin etme, eksik değeri tamamlama, düzeltme yapma.
- Boş bırakılmış ya da okunamayan alan için "" yaz.
- Türkçe karakterleri (ç, ğ, ı, İ, ö, ş, ü) yazıldığı gibi koru.
- Etiket metinlerini (ör. "Adı Soyadı") değer olarak yazma.
- Belge Ek-16 değilse is_ek16 alanını false yap ve diğer alanları boş bırak."""


def _response_schema() -> dict[str, Any]:
    properties: dict[str, Any] = {"is_ek16": {"type": "BOOLEAN", "description": "Belge Ek-16 Staj Kabul Formu mu"}}
    properties.update({name: {"type": "STRING", "description": text} for name, text in TEXT_FIELDS.items()})
    properties.update({name: {"type": "BOOLEAN", "description": text} for name, text in FLAG_FIELDS.items()})
    return {"type": "OBJECT", "properties": properties, "required": list(properties)}


def guess_image_mime(image: bytes) -> str:
    if image.startswith(b"\x89PNG"):
        return "image/png"
    if image.startswith(b"\xff\xd8"):
        return "image/jpeg"
    raise ReaderError("Word belgesindeki görüntü PNG ya da JPEG değil; okunamadı.", GeminiFormReader.name)


class GeminiClient:
    """Gemini REST ucuyla konuşan ince katman (testlerde sahtesiyle değiştirilir)."""

    def __init__(self, api_key: str, model: str, timeout: int, thinking_level: str = "") -> None:
        self._api_key, self._model, self._timeout = api_key, model, timeout
        self._thinking_level = thinking_level

    def extract_json(self, content: bytes, mime_type: str) -> dict[str, Any]:
        if not self._api_key:
            raise ReaderUnavailableError("Taranmış belge okuma için Gemini API anahtarı (GEMINI_API_KEY) tanımlı değil.")
        generation_config: dict[str, Any] = {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": _response_schema(),
        }
        if self._thinking_level:
            # Form okumak uzun akıl yürütme gerektirmez; düşük düzey yanıtı belirgin biçimde hızlandırır.
            generation_config["thinkingConfig"] = {"thinkingLevel": self._thinking_level}
        body = {
            "contents": [{"parts": [
                {"text": PROMPT},
                {"inline_data": {"mime_type": mime_type, "data": base64.b64encode(content).decode("ascii")}},
            ]}],
            "generationConfig": generation_config,
        }
        request = urllib.request.Request(
            API_URL.format(model=self._model),
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self._api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as exc:
            error = ReaderUnavailableError if exc.code in TRANSIENT_HTTP_CODES else ReaderError
            raise error(self._http_error_message(exc.code)) from exc
        except (socket.timeout, TimeoutError) as exc:
            raise ReaderUnavailableError(TIMEOUT_MESSAGE) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise ReaderUnavailableError(TIMEOUT_MESSAGE) from exc
            raise ReaderUnavailableError(
                "Gemini servisine ulaşılamadı; internet bağlantısını kontrol edip yeniden deneyin."
            ) from exc
        return self._parse(payload)

    @staticmethod
    def _http_error_message(code: int) -> str:
        if code == 429:
            return "Gemini kullanım kotası doldu; belgeyi daha sonra yeniden yükleyin."
        if code in (500, 502, 503, 504):
            return "Gemini şu anda yoğun ya da erişilemiyor; belgeyi birkaç dakika sonra yeniden yükleyin."
        if code in (401, 403):
            return "Gemini API anahtarı geçersiz ya da yetkisiz."
        if code == 404:
            return "Ayarlardaki Gemini modeli (GEMINI_MODEL) bulunamadı."
        return f"Gemini isteği başarısız oldu (HTTP {code})."

    @staticmethod
    def _parse(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            candidate = payload["candidates"][0]
            text = "".join(part.get("text", "") for part in candidate["content"]["parts"])
            result = json.loads(text)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            reason = (payload.get("promptFeedback") or {}).get("blockReason")
            message = "Gemini belgeyi okuyamadı" + (f" ({reason})" if reason else "") + "."
            raise ReaderError(message) from exc
        if not isinstance(result, dict):
            raise ReaderError("Gemini beklenmeyen biçimde yanıt verdi.")
        return result


class GeminiFormReader(DocumentReader):
    name = "gemini"

    def __init__(self, client: GeminiClient | None = None) -> None:
        self._client = client

    @property
    def client(self) -> GeminiClient:
        if self._client is None:
            gemini = settings.GEMINI
            self._client = GeminiClient(gemini["API_KEY"], gemini["MODEL"], gemini["TIMEOUT"], gemini["THINKING_LEVEL"])
        return self._client

    def _extract(self, content: bytes, document: "Document") -> Ek16Data:
        extension = Path(document.original_filename).suffix.lower()
        mime_type = MIME_TYPES.get(extension)
        if mime_type is None:
            raise ReaderError("Bu dosya türü Gemini ile okunamıyor.")
        return self._read(content, mime_type)

    def read_image_bytes(self, image: bytes, document: "Document") -> Ek16Data:
        """Word içine yapıştırılmış taranmış sayfa gibi, dosyadan çıkarılmış görüntüyü okur."""
        data = self._read(image, guess_image_mime(image))
        data.read_method = self.name
        return data

    def _read(self, content: bytes, mime_type: str) -> Ek16Data:
        try:
            result = self.client.extract_json(content, mime_type)
        except ReaderError as exc:
            exc.reader_name = exc.reader_name or self.name  # otomatik okuyucu üzerinden gelse de kaynak görünsün
            raise
        if result.get("is_ek16") is False:
            raise ReaderError("Yüklenen belge Ek-16 Staj Kabul Formu olarak tanınmadı.", self.name)
        raw = {name: str(result.get(name) or "") for name in TEXT_FIELDS}
        national_id, nationality = split_identity(raw.pop("_identity"))
        raw["national_id"], raw["nationality"] = national_id or "", nationality or ""
        data = Ek16Data.from_raw(raw)
        for name in FLAG_FIELDS:
            setattr(data, name, result.get(name) is True)
        return data
