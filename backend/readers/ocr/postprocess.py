"""TrOCR çıktısının alan türüne göre düzeltilmesi.

El yazısı tanıyıcıları karakter düzeyinde tipik hatalar yapar: rakam yazılması gereken yerde
'O', 'l', 'S' gibi benzer harfler üretir, boşlukları kaçırır, Türkçe harflerin (ş, ğ, ı, İ)
noktalarını/çengellerini atlar. Bu modül alanın ne tür bir bilgi taşıdığını bilerek bu hataları
düzeltir:

  * Sayısal parçalar (kimlik no, öğrenci no, tarih, telefon, gün sayısı): çoğunluğu rakam olan
    kelimelerde karışan harfler rakama çevrilir (karışıklık tablosu).
  * Tarih: rakamlar GG.AA.YYYY kalıbına oturtulur.
  * Telefon: numara +90 xxx xxx xx xx düzenine getirilir. Küçük '+' işareti OCR'da sık sık kaybolur
    ya da başka bir işarete dönüşür ('*90', '.90', '190', '+290', '90 555…'); ülke kodu 90 okunmuşsa
    '+' geri konur. Ülke kodu hiç yazılmamışsa ('0555…', '555…') +90 EKLENMEZ (biçim kuralının
    ihlali gizlenmesin).
  * E-posta / web adresi: noktası düşmüş uzantılar geri konur ('ornekcomtr' -> 'ornek.com.tr');
    '@' okunmamışsa (el yazısında sık sık 'd', 'b', 'o' okunur) bilinen alan adlarından yeri bulunur.
    Bilinen alan adları: öğrencinin kayıttaki e-postası ve formun kendi içindeki staj yeri web adresi
    ile e-postaları (aynı firmanın adresleri birbirini doğrular).
  * E/H alanları: tek harf beklendiği için ilk harfe bakılır.
  * Sözlük destekli Türkçe karakter geri kazanımı: OCR metni, aksan ve büyük/küçük harf farkı
    yok sayıldığında beklenen değerlerden biriyle (öğrencinin veri setindeki adı, adresi,
    bölüm adları) BİREBİR aynıysa, beklenen değerin doğru yazımı kullanılır. Yalnızca
    aksan farkı düzeltilir; tek harf bile farklıysa metin olduğu gibi bırakılır.
"""
import re
import unicodedata
from collections.abc import Iterable

from ..ek16 import DATE_FIELDS
from ..parsing import normalize_tr

# Rakam bekleyen yerde sık karışan harfler -> rakam
_DIGIT_CONFUSIONS = str.maketrans(
    {
        "O": "0", "o": "0", "D": "0", "Q": "0", "U": "0",
        "I": "1", "l": "1", "|": "1", "i": "1", "!": "1", "ı": "1", "İ": "1", "L": "1",
        "Z": "2", "z": "2",
        "S": "5", "s": "5", "$": "5", "Ş": "5", "ş": "5",
        "G": "6", "b": "6",
        "T": "7",
        "B": "8",
        "g": "9", "q": "9",
    }
)
_FOLD = str.maketrans("çğıöşüâîûÇĞIİÖŞÜÂÎÛ", "cgiosuaiuCGIIOSUAIU")
NUMERIC_FIELDS = (
    "student_number",
    "previous_internship_days",
    "work_days",
    "employee_count",
    "engineer_count",
)
YES_NO_FIELDS = ("is_abroad", "works_weekend", "is_paid")
PHONE_FIELDS = ("company_phone", "company_fax", "supervisor_phone")
EMAIL_FIELDS = ("company_email", "supervisor_email")
SEMESTERS = {"guz": "Güz", "bahar": "Bahar", "yaz": "Yaz"}


def fold(text: str) -> str:
    """Aksanları ve büyük/küçük harfi yok sayan karşılaştırma anahtarı ('Şükrü' -> 'sukru')."""
    text = normalize_tr(text).translate(_FOLD)
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def levenshtein(a: str, b: str) -> int:
    """Düzenleme uzaklığı: a'yı b'ye çevirmek için gereken en az ekleme/silme/değiştirme sayısı.

    Dinamik programlama: önceki satır (a'nın ilk i-1 harfi) üzerinden her hücre
    min(silme, ekleme, değiştirme) ile doldurulur; bellek O(len(b)).
    """
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        current = [i]
        for j, ch_b in enumerate(b, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ch_a != ch_b)))
        previous = current
    return previous[-1]


def fix_numeric_tokens(text: str, numeric_field: bool = False) -> str:
    """Rakam olması gereken kelimelerdeki benzer harfleri rakama çevirir ('2O26-2O27' -> '2026-2027').

    Alanın tamamı sayıysa (kimlik no, tarih, gün sayısı) içinde en az bir rakam olan her kelime
    düzeltilir ('1OOOOOOO146'). Karışık alanlarda (telefonlu iletişim hücresi) yalnızca
    çoğunluğu rakam olan kelimelere dokunulur; 'T.C.' gibi rakamsız kelimeler hiç değişmez.
    """

    def fix(token: str) -> str:
        letters_digits = [ch for ch in token if ch.isalnum()]
        digits = sum(ch.isdigit() for ch in letters_digits)
        if not digits:
            return token
        if numeric_field or digits / len(letters_digits) >= 0.5:
            return token.translate(_DIGIT_CONFUSIONS)
        return token

    return " ".join(fix(token) for token in text.split())


def normalize_date(text: str) -> str:
    text = fix_numeric_tokens(text, numeric_field=True)
    digits = re.sub(r"\D", "", text)
    groups = re.findall(r"\d+", text)
    if len(groups) == 3:
        day, month, year = groups
        return f"{day.zfill(2)}.{month.zfill(2)}.{year}"
    if len(digits) == 8:  # ayırıcılar okunmamış: 10052004
        return f"{digits[:2]}.{digits[2:4]}.{digits[4:]}"
    return text


def normalize_phone(text: str) -> str:
    fixed = fix_numeric_tokens(text, numeric_field=True)
    compact = re.sub(r"[\s().-]", "", fixed)
    national = _national_after_plus90(compact)
    return _format_tr_phone(national) if national else fixed  # ülke kodu yoksa dokunulmaz; biçim kuralı raporlar


# Türkiye'de ulusal numara (ülke kodundan sonraki 10 hane) 2-4 (sabit hat), 5 (mobil) ya da 8 (850) ile başlar.
_NATIONAL = r"([2-58]\d{9})"
_PLUS90_PATTERNS = (
    re.compile(r"\+90" + _NATIONAL),  # doğru okunmuş
    # '+' başka bir işaret, harf ya da rakam olarak okunmuş: '*90…', '•90…', 't90…', '190…', '290…'
    re.compile(r"(?:[^\w\s]|[a-zA-Z_]|\d)90" + _NATIONAL),
    # '+' okunmuş ama yanına bir karakter eklenmiş: '+190…', '+290…', '1+90…'
    re.compile(r"(?:\+\d|[^+]\+)90" + _NATIONAL),
    # '+' hiç okunmamış: ülke kodu 90 ile başlayan 12 hane. 0 ile başlayan 11 haneli ulusal yazım buna uymaz.
    re.compile(r"90" + _NATIONAL),
)


def _national_after_plus90(compact: str) -> str | None:
    for pattern in _PLUS90_PATTERNS:
        match = pattern.fullmatch(compact)
        if match:
            return match.group(1)
    return None


def _format_tr_phone(national: str) -> str:
    return f"+90 {national[:3]} {national[3:6]} {national[6:8]} {national[8:]}"


# TrOCR e-postadaki noktaları çoğu zaman '-' ya da hiç okumaz; bilinen alan adı uzantılarının önündeki
# '-' noktaya çevrilir ('ornek-com-tr' -> 'ornek.com.tr'). Alan adındaki gerçek '-' karakterlerine dokunulmaz.
_DOMAIN_SUFFIX = re.compile(r"[-,](?=(?:com|edu|org|net|gov|bel|k12|av|gen|tr)\b)")


_TLD = r"(?:com|net|org|edu|gov|info|biz)"
_EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+$")
# El yazısındaki '@' işaretinin OCR'da okunduğu karakterler
_AT_RING = re.compile(r"@[OD]")
_AT_LOOKALIKES = frozenset("abdoqg069©&")


def restore_domain_dots(domain: str) -> str:
    """Noktası düşmüş bilinen uzantıları geri koyar: 'ornekcomtr' -> 'ornek.com.tr', 'ornek.comtr' -> 'ornek.com.tr'.

    Yalnızca yaygın uzantılara (com, net, org, edu, gov, info, biz; ardından isteğe bağlı tr) bakılır;
    uzantısı tanınmayan alan adına dokunulmaz.
    """
    domain = domain.strip(".")
    if "." not in domain:
        match = re.fullmatch(rf"(.+?)({_TLD})(tr)?", domain)
        if match:
            return f"{match[1]}.{match[2]}" + (".tr" if match[3] else "")
        return domain
    return re.sub(rf"\.({_TLD})tr$", r".\1.tr", domain)


def normalize_email(text: str) -> str:
    text = text.replace(" ", "").replace("(at)", "@").replace("©", "@")
    # El yazısındaki '@' işaretinin dış çemberi ayrıca büyük 'O' ya da 'D' okunabilir ('k@Omarmara',
    # 'ayse@Dogrenci'). E-posta küçük harfle yazıldığı için '@'tan hemen sonraki büyük 'O'/'D' silinir;
    # küçük harflere dokunulmaz ('@ogrenci', '@dogus').
    text = _AT_RING.sub("@", text).lower()
    text = _DOMAIN_SUFFIX.sub(".", text).strip(".,-\"'(")
    local, at, domain = text.partition("@")
    return f"{local}@{restore_domain_dots(domain)}" if at else text


def _alnum(text: str) -> str:
    return re.sub(r"[\W_]+", "", fold(text))


def domain_of(email: str) -> str:
    """İyi biçimli bir e-postanın alan adı ('' değilse)."""
    return email.partition("@")[2] if _EMAIL_SHAPE.match(email or "") else ""


def restore_email(text: str, domains: Iterable[str], expected_locals: Iterable[str] = ()) -> str:
    """'@' işareti okunmamış ya da alan adı bozulmuş e-postayı bilinen alan adlarıyla onarır.

    * '@' yoksa: metnin sonu, bilinen bir alan adına (noktalar yok sayılarak) en fazla küçük bir
      farkla uyuyorsa ayrım noktası orasıdır. Hemen öncesindeki karakter '@'ın okunduğu tipik
      karakterlerdense ('d', 'b', 'o'…) o karakter '@' sayılır; değilse '@' hiç okunmamıştır. Beklenen
      kullanıcı adı biliniyorsa (öğrencinin kaydı) iki yorumdan ona yakın olanı seçilir.
    * '@' varsa: alan adı noktalar dışında bilinen bir alan adıyla aynıysa o yazım alınır.
    İyi biçimli bir e-postaya ve hiçbir bilinen alan adına uymayan metne dokunulmaz.
    """
    if not text:
        return text
    known = [(domain, _alnum(domain)) for domain in dict.fromkeys(domains) if domain and "." in domain]
    local, at, domain = text.partition("@")
    if at:  # yalnızca noktaları farklıysa bilinen yazım alınır ('ogrenciedu.tr' -> 'ogrenci.edu.tr')
        return next((f"{local}@{name}" for name, key in known if _alnum(domain) == key), text)
    if _EMAIL_SHAPE.match(text):
        return text

    best: tuple[int, int, str] | None = None  # (uzaklık, -ayrım noktası, alan adı)
    for name, key in known:
        for split in range(1, len(text)):
            tail = _alnum(text[split:])
            if abs(len(tail) - len(key)) > 2:
                continue
            distance = levenshtein(tail, key)
            if distance <= max(1, len(key) // 8) and (best is None or (distance, -split) < best[:2]):
                best = (distance, -split, name)
    if best is None:
        return text
    local = text[: -best[1]].rstrip(".")
    options = [local]
    if len(local) > 1 and local[-1] in _AT_LOOKALIKES:
        options.insert(0, local[:-1])  # varsayılan: son karakter yanlış okunmuş '@'
    expected = [_alnum(item.partition("@")[0]) for item in expected_locals if item]
    if expected:
        options.sort(key=lambda option: min(levenshtein(_alnum(option), want) for want in expected))
    return f"{options[0]}@{best[2]}"


# E/H soruları iki değerli kapalı bir kümedir; tek harfi tanımada TrOCR'ın sık yaptığı şekil benzerliği
# karışıklıkları (eğik çizilmiş H -> '#', E -> '€') doğru harfe eşlenir.
_YES_NO_GLYPHS = {"e": "E", "€": "E", "h": "H", "#": "H"}


def normalize_yes_no(text: str) -> str:
    symbols = [ch for ch in text if not ch.isspace() and ch not in ".,;:'\"()"]
    if not symbols:
        return text
    return _YES_NO_GLYPHS.get(fold(symbols[0]).lower(), text)


def normalize_nationality(text: str) -> str:
    """Uyruk: 'T.C.' yazımı tek harf hatasıyla okunduysa ('TLC .', 'T.C' , 'TC.') düzeltilir.

    Yanlış okunan 'T.C.' yabancı uyruk sanılırsa kimlik numarasına yanıltıcı '99 ile başlamalı'
    hatası verilir; bu yüzden iki harflik bu kısaltma bir harf toleransla tanınır.
    """
    text = tidy_punctuation(text)
    letters = re.sub(r"[^a-z]", "", fold(text).lower())
    if letters and len(letters) <= 3 and levenshtein(letters, "tc") <= 1 and letters[0] == "t":
        return "T.C."
    return text


def tidy_punctuation(text: str) -> str:
    """TrOCR'ın noktalama öncesine koyduğu boşlukları ve satır sonuna eklediği tek başına işaretleri temizler.

    'Mah . Teknopark Cad . No. 5 , Daire : 1 .' -> 'Mah. Teknopark Cad. No. 5, Daire: 1'
    'A.Ş.' gibi kelimeye bitişik noktalar korunur.
    """
    text = re.sub(r"\s+[.,;:!?'\"(-]+$", "", text)  # sona tek başına eklenmiş işaret ('Öztürk .')
    text = re.sub(r"\s+([,.:;!?)])", r"\1", text)
    text = re.sub(r"([(])\s+", r"\1", text)
    text = re.sub(r"\.{2,}", ".", text)
    text = re.sub(r",(?:\s*,)+", ",", text)  # 'Cad, , No' -> 'Cad, No'

    text = re.sub(r",(?=\S)", ", ", text)
    return re.sub(r"(?:^[\s.,;:!?'\"(-]+|(?<=\s)[.,;:!?'\"(-]+$|\s+$)", "", text).rstrip(" ,;:!'\"(")


def normalize_academic_year(text: str) -> str:
    """'2026-2O27 guz' -> '2026-2027 Güz'"""
    text = fix_numeric_tokens(text, numeric_field=True)
    years = re.findall(r"\d{4}", text)
    semester = next((SEMESTERS[key] for key in SEMESTERS if key in fold(text)), None)
    if semester is None:  # 'GHz' -> 'Güz': üç değerli kapalı küme, tek harf hatasına izin verilir
        words = re.findall(r"[^\W\d_]{3,}", fold(text))
        close = {SEMESTERS[key] for word in words for key in SEMESTERS if levenshtein(word, key) <= 1}
        semester = close.pop() if len(close) == 1 else None
    if len(years) == 2:
        return f"{years[0]}-{years[1]}" + (f" {semester}" if semester else "")
    return text


def restore_from_lexicon(text: str, candidates: Iterable[str]) -> str:
    """OCR metni bir adayla aksan/büyük-küçük harf dışında aynıysa adayın yazımını döndürür."""
    key = re.sub(r"[\W_]+", "", fold(text))
    if not key:
        return text
    for candidate in candidates:
        if candidate and re.sub(r"[\W_]+", "", fold(candidate)) == key:
            return candidate
    return text


class FieldPostprocessor:
    """Ham OCR metinlerini (alan -> metin) alan türüne göre düzeltir."""

    def __init__(self, lexicon: dict[str, list[str]] | None = None) -> None:
        # alan -> beklenen yazımlar (ör. student_full_name -> ["Ayşe Yılmaz"])
        self._lexicon = lexicon or {}

    def process(self, raw: dict[str, str]) -> dict[str, str]:
        processed = {name: self.process_field(name, text) for name, text in raw.items()}
        return self._repair_company_addresses(processed)

    @staticmethod
    def _repair_company_addresses(values: dict[str, str]) -> dict[str, str]:
        """Staj yeri web adresi ve e-postaları çoğunlukla aynı alan adını taşır: biri doğru okunduysa
        ötekilerdeki düşmüş '@' ya da noktalar onunla onarılır."""
        website = values.get("company_website", "")
        domains = [website] + [domain_of(values.get(name, "")) for name in EMAIL_FIELDS]
        for name in EMAIL_FIELDS:
            if values.get(name):
                values[name] = restore_email(values[name], domains)
        if website and "." not in website:
            values["company_website"] = next(
                (domain for domain in domains[1:] if domain and _alnum(domain) == _alnum(website)), website)
        return values

    def process_field(self, field_name: str, text: str) -> str:
        text = " ".join(text.split())
        if not text:
            return text
        if field_name in DATE_FIELDS:
            text = normalize_date(text)
        elif field_name == "national_id":  # 'kimlik no / uyruk' hücresi: iki parça ayrı temizlenir
            text = self._identity(text)
        elif field_name in NUMERIC_FIELDS:
            text = fix_numeric_tokens(text, numeric_field=True)
        elif field_name == "company_website":
            text = restore_domain_dots(_DOMAIN_SUFFIX.sub(".", text.replace(" ", "").lower()).strip(".,-\"'("))
        elif field_name in YES_NO_FIELDS:
            text = normalize_yes_no(text)
        elif field_name in PHONE_FIELDS:
            text = normalize_phone(text)
        elif field_name in EMAIL_FIELDS:
            text = normalize_email(text)
        elif field_name == "academic_year":
            text = normalize_academic_year(text)
        elif field_name == "_contact":
            text = self._contact(text)
        else:
            text = tidy_punctuation(text)
        if field_name in self._lexicon:
            text = restore_from_lexicon(text, self._lexicon[field_name])
        return text

    def _identity(self, text: str) -> str:
        """'10000000146 / T.C.' hücresi: önce ikiye ayrılır, rakam düzeltmesi yalnızca numaraya uygulanır
        (yoksa 'T.C.' içindeki T de 7 olurdu). '/' okunmamışsa numara, baştaki rakam ağırlıklı kelimelerdir."""
        number, slash, nationality = text.partition("/")
        if not slash:
            words = text.split()
            count = 0
            for word in words:
                alnum = [ch for ch in word if ch.isalnum()]
                if not alnum or sum(ch.isdigit() for ch in alnum) / len(alnum) < 0.5:
                    break  # '!' gibi tek başına işaret: '/' yanlış okunmuş, uyruk başlıyor
                count += 1
            number, nationality = " ".join(words[:count]), " ".join(words[count:])
        number = fix_numeric_tokens(number, numeric_field=True)
        number = re.sub(r"(?<=\d)[\s,.]+(?=\d)", "", number).strip(" ,.")
        nationality = normalize_nationality(nationality) if nationality.strip() else ""
        return f"{number} / {nationality}" if nationality else number

    def _contact(self, text: str) -> str:
        """'e-posta / telefon' hücresi: e-postanın boşlukları kapatılır, telefon kısmı düzeltilir."""
        if "/" in text:
            parts = re.split(r"\s*/\s*", text, maxsplit=1)
        else:  # ayırıcı okunmamış: telefon '+' ya da rakamla başlar
            match = re.search(r"\s(?=[+\d])", text)
            parts = [text[: match.start()], text[match.end() :]] if match else [text]
        email = normalize_email(parts[0])
        if "student_email" in self._lexicon:
            expected = self._lexicon["student_email"]
            email = restore_email(email, [domain_of(item) for item in expected], expected)
            email = restore_from_lexicon(email, expected)
        phone = normalize_phone(parts[1]) if len(parts) > 1 else ""
        return f"{email} / {phone}".strip(" /")
