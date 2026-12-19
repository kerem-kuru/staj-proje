"""Google Forms ile konuşan düşük seviye katman: URL çözümleme, form yapısını okuma, yanıt gönderme.

Google Forms herkese açık bir "yanıt gönderme" API'si sunmaz; tarayıcının yaptığı işlem taklit
edilir:
  1. Formun herkese açık sayfası (viewform) indirilir. Sayfa, formun tüm yapısını
     `FB_PUBLIC_LOAD_DATA_` adlı bir JavaScript dizisinde taşır. Bu dizi JSON olarak ayrıştırılır;
     her sorunun başlığı, türü ve gönderimde kullanılacak `entry.<numara>` kimliği buradan alınır.
  2. Yanıt, formun `formResponse` adresine `entry.<numara>=değer` alanlarıyla POST edilir.
Tarih sorularında değer `entry.<n>_year`, `_month`, `_day` olarak üç parçada gönderilir.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

FORM_URL_RE = re.compile(r"^https://docs\.google\.com/forms/d/e/([A-Za-z0-9_-]{20,})/(viewform|formResponse)\b")
SHORT_URL_RE = re.compile(r"^https://forms\.gle/[A-Za-z0-9]+/?$")
EDIT_URL_RE = re.compile(r"^https://docs\.google\.com/forms/d/(?!e/)[A-Za-z0-9_-]+/edit")
LOAD_DATA_RE = re.compile(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(.*?);\s*</script>", re.S)
USER_AGENT = "Mozilla/5.0 (staj-belge-denetimi)"

# Google Forms soru türleri (FB_PUBLIC_LOAD_DATA_ içindeki sayısal kodlar)
TYPE_SHORT_TEXT, TYPE_PARAGRAPH, TYPE_DATE, TYPE_PAGE_BREAK = 0, 1, 9, 8
FILLABLE_TYPES = {TYPE_SHORT_TEXT, TYPE_PARAGRAPH, TYPE_DATE}


class GoogleFormError(Exception):
    """Mesajı kullanıcıya gösterilir."""


@dataclass(frozen=True)
class FormQuestion:
    entry_id: int
    title: str
    kind: int
    required: bool

    @property
    def fillable(self) -> bool:
        return self.kind in FILLABLE_TYPES


@dataclass(frozen=True)
class FormDefinition:
    form_id: str
    title: str
    questions: tuple[FormQuestion, ...]
    page_count: int

    @property
    def response_url(self) -> str:
        return f"https://docs.google.com/forms/d/e/{self.form_id}/formResponse"

    @property
    def view_url(self) -> str:
        return f"https://docs.google.com/forms/d/e/{self.form_id}/viewform"


@dataclass(frozen=True)
class HttpResponse:
    status: int
    url: str  # yönlendirmelerden sonraki son adres
    text: str


class HttpClient(ABC):
    @abstractmethod
    def get(self, url: str) -> HttpResponse: ...

    @abstractmethod
    def post(self, url: str, data: list[tuple[str, str]]) -> HttpResponse: ...


class UrllibClient(HttpClient):
    def __init__(self, timeout: float = 10) -> None:
        self._timeout = timeout

    def get(self, url: str) -> HttpResponse:
        return self._send(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}))

    def post(self, url: str, data: list[tuple[str, str]]) -> HttpResponse:
        body = urllib.parse.urlencode(data).encode()
        request = urllib.request.Request(
            url,
            data=body,
            headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"},
        )
        return self._send(request)

    def _send(self, request: urllib.request.Request) -> HttpResponse:
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                text = response.read().decode("utf-8", errors="replace")
                return HttpResponse(response.status, response.geturl(), text)
        except urllib.error.HTTPError as exc:
            return HttpResponse(exc.code, exc.geturl() or request.full_url, "")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise GoogleFormError("Google Forms'a ulaşılamadı. İnternet bağlantısını kontrol edip tekrar deneyin.") from exc


def check_url_format(url: str) -> None:
    """Yalnızca adresin biçimine bakar (ağ isteği yapmaz)."""
    url = url.strip()
    if EDIT_URL_RE.match(url):
        raise GoogleFormError(
            "Bu adres formun düzenleme bağlantısı. Formda 'Gönder' > bağlantı simgesiyle alınan "
            "yanıt bağlantısını (docs.google.com/forms/d/e/.../viewform ya da forms.gle/...) girin."
        )
    if not (FORM_URL_RE.match(url) or SHORT_URL_RE.match(url)):
        raise GoogleFormError(
            "Geçerli bir Google Form adresi değil. Adres https://docs.google.com/forms/d/e/.../viewform "
            "ya da https://forms.gle/... biçiminde olmalı."
        )


def load_form(url: str, client: HttpClient) -> FormDefinition:
    """Formu indirip yapısını çıkarır; form herkese açık değilse ya da bulunamazsa hata verir."""
    check_url_format(url)
    response = client.get(url.strip())
    if "accounts.google.com" in response.url or "ServiceLogin" in response.url:
        raise GoogleFormError(
            "Form oturum açmayı gerektiriyor. Form ayarlarında 'Kuruluş kullanıcılarıyla sınırla' ve "
            "'E-posta adreslerini topla (doğrulanmış)' seçeneklerini kapatın."
        )
    if response.status == 404:
        raise GoogleFormError("Form bulunamadı. Adresin doğru olduğundan ve formun silinmediğinden emin olun.")
    if response.status != 200:
        raise GoogleFormError(f"Form açılamadı (HTTP {response.status}).")
    match = FORM_URL_RE.match(response.url)
    form_id = match.group(1) if match else _form_id_from_html(response.text)
    return parse_form(response.text, form_id)


def _form_id_from_html(html: str) -> str:
    match = re.search(r"/forms/d/e/([A-Za-z0-9_-]{20,})/", html)
    if not match:
        raise GoogleFormError("Adres bir Google Form'a yönlenmiyor.")
    return match.group(1)


def parse_form(html: str, form_id: str) -> FormDefinition:
    match = LOAD_DATA_RE.search(html)
    if not match:
        raise GoogleFormError("Sayfa bir Google Form değil ya da form yanıt kabul etmiyor.")
    try:
        data = json.loads(match.group(1))
        items = data[1][1] or []
        title = str(data[1][8] or data[3] or "") if len(data[1]) > 8 else ""
    except (ValueError, IndexError, TypeError) as exc:
        raise GoogleFormError("Form yapısı okunamadı.") from exc

    questions: list[FormQuestion] = []
    pages = 1
    for item in items:
        kind = item[3] if len(item) > 3 else None
        if kind == TYPE_PAGE_BREAK:
            pages += 1
            continue
        entries = item[4] if len(item) > 4 and item[4] else []
        if not entries:
            continue  # başlık, açıklama, görsel gibi yanıt almayan öğeler
        entry = entries[0]
        questions.append(
            FormQuestion(entry_id=int(entry[0]), title=str(item[1] or ""), kind=int(kind), required=bool(entry[2]))
        )
    return FormDefinition(form_id=form_id, title=title, questions=tuple(questions), page_count=pages)


def encode_answer(question: FormQuestion, value: str | date) -> list[tuple[str, str]]:
    key = f"entry.{question.entry_id}"
    if question.kind == TYPE_DATE and isinstance(value, date):
        return [(f"{key}_year", str(value.year)), (f"{key}_month", str(value.month)), (f"{key}_day", str(value.day))]
    if isinstance(value, date):
        value = value.strftime("%d.%m.%Y")
    return [(key, value)]


def submit(form: FormDefinition, answers: list[tuple[FormQuestion, str | date]], client: HttpClient) -> None:
    data: list[tuple[str, str]] = []
    for question, value in answers:
        data.extend(encode_answer(question, value))
    # Çok sayfalı formlarda Google tüm sayfaların görüldüğünü bekler.
    data.append(("pageHistory", ",".join(str(page) for page in range(form.page_count))))
    data.append(("fvv", "1"))
    response = client.post(form.response_url, data)
    if response.status != 200:
        raise GoogleFormError(f"Google Form yanıtı kabul etmedi (HTTP {response.status}).")
