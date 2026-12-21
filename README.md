# Staj Belge Denetimi (Ek-16)

Mühendislik öğrencilerinin staj başvurusunda teslim ettiği **Ek-16 Staj Kabul Formu**'nu otomatik
denetleyen bir web uygulaması.

Staj kabul formları bugün çoğunlukla elden teslim ediliyor ve staj komisyonu her formu tek tek
kontrol ediyor. Boş bırakılan alanlar, yanlış hesaplanan gün sayıları, eksik kaşe ya da geç teslim
gibi hatalar ancak bu aşamada fark ediliyor ve form öğrenciye geri dönüyor. Bu uygulamada öğrenci
formunu sisteme yüklüyor. Sistem formdaki bilgileri okuyup kurallara göre denetliyor ve eksikleri
anında, Türkçe ve madde madde raporluyor. Öğrenci hatalı formu düzeltip yeniden yüklüyor. Kurallardan
geçen form komisyonun onayına düşüyor.

Sistem yalnızca Ek-16 işler: farklı bir belge yüklenirse reddedilir.

## Ne yapıyor?

**Öğrenci**
- Okulun öğrenci listesinde kayıtlı numarasıyla hesap açar.
- Staj yapacağı haftalık günleri ve tarih aralığını seçip Ek-16'yı yükler (PDF, Word, JPEG, PNG). Belge arka
  planda okunup denetlenir; sayfa sonuç hazır olunca kendiliğinden güncellenir.
- El yazısıyla doldurulup taranmış ya da fotoğrafı çekilmiş formlar sunucuda PaddleOCR ile okunur.
- Formdan okunan bilgileri ve bulunan her hatayı/uyarıyı ayrı ayrı inceler.
- "Hatalı/Eksik" çıkan formu düzeltip yeniden yükler; önceki denetim raporları saklanır.
- Staj evrakı teslim Google Form'unun adresini girer. Adres geçersizse pop-up uyarı çıkar; belge
  "Tamamlandı" olunca Ek-16'daki bilgiler forma otomatik kaydedilir.

**Yönetici (staj komisyonu)**
- Öğrenci veri setini CSV olarak içe aktarır; veri setinde olmayan tek bir öğrenciyi de yönetici "Öğrenci veri seti"
  sayfasındaki formdan ekleyebilir ya da kaydı düzeltebilir (CSV ile aynı sütunlar ve aynı çeviriler).
- Başvuruları statü, bölüm, okuma yöntemi (PDF/Word/tarama), Google Form durumu, yükleme ve staj tarihine göre
  filtreler, arar ve sıralar; raporlarını, okunan bilgileri ve geçmişini inceler. Tamamlananlar ayrı sekmededir.
- "Raporlar" sayfasında statü/bölüm dağılımı, en sık hatalar, en çok hata alan alanlar ve okuma yöntemlerini görür;
  Google Form'a gönderilen başvuru ve gönderim sayısını, her öğrencinin form kaydını ve forma gönderilen yanıtları
  (önceki gönderimler dahil) inceler; filtrelenmiş listeyi bulgularıyla ve "Google Form" sayfasıyla (son gönderimdeki
  yanıtlar soru başına sütun) birlikte Excel raporu olarak indirir.
- Onaylanan belgeyi "Tamamlandı" olarak işaretler ya da gerekçe yazarak geri çevirir.
- Tamamlanan belgelerden fakültenin Ek-17 (MF-OGR-EK-17 Staj Başvuru Listesi) Excel şablonunu otomatik üretir.

## Belge statüleri

```
Yüklendi → İnceleniyor → Onaylandı → Tamamlandı
                       ↘ Hatalı/Eksik → (düzeltilip yeniden yüklenir) → Yüklendi …
```

- Denetim yüklemeden sonra arka plan işçisinde çalışır (Yüklendi → İnceleniyor): hata yoksa **Onaylandı**,
  varsa **Hatalı/Eksik**. Sunucu kapanırsa yarım kalanlar `python manage.py process_pending` ile işlenir.
- **Tamamlandı** statüsündeki belgeyi öğrenci değiştiremez ve silemez. Yalnızca yönetici güncelleyip silebilir.

## Neleri denetliyor?

Form, Kocaeli Üniversitesi Mühendislik Fakültesi Staj Kabul Formu (Ek-16) şablonuna göre okunur.

| Kural | Örnek bulgu |
|-------|-------------|
| Zorunlu alanların dolu olması (faks ve web adresi hariç) | 'Staj yeri adı' alanı boş bırakılmış. |
| Değerlerin biçimi (tarih, E/H, sayı) | 'Staj başlama tarihi' alanındaki '32.13.2027' değeri anlaşılamadı; GG.AA.YYYY biçiminde yazılmalı. |
| Veri setindeki kayıtla eşleşme (numara, ad soyad, kimlik no, uyruk, doğum tarihi, adres, önceki staj günü, e-posta, telefon, sağlık statüsü, bölüm) | Belgedeki 'Doğum tarihi' öğrenci kaydıyla uyuşmuyor. |
| Uyruğa göre kimlik kontrolü: T.C. için algoritma, yabancı uyruk için 11 hane ve 99 ile başlama | Yabancı uyruklu öğrencinin kimlik numarası 11 haneli olmalı ve 99 ile başlamalı. |
| E-posta biçimi | 'Yetkili e-posta adresi' geçerli bir e-posta adresi değil. |
| Telefon biçimi: `+90 xxx xxx xx xx` | 'Öğrenci telefon no' +90 xxx xxx xx xx biçiminde olmalı. |
| Adres: Mahalle, Cadde/Sokak, Bina No, Daire No, İlçe/İl sırası (staj yeri adresinde uyarı) | 'İkametgâh adresi' Mahalle, Cadde/Sokak, Bina No, Daire No, İlçe/İl sırasıyla ve tam yazılmalı … |
| Öğretim yılı: yarıyıl bilgisi, ardışık yıllar, teslim yılı ve staj tarihleriyle uyum | Öğretim yılındaki yıllar ardışık olmalı (ör. 2026-2027). |
| Formun staj başlangıcından en az 30 gün önce teslimi, önerilen tarih | … Önerilen teslim tarihi en geç 17.04.2027; bugün teslim için staj en erken 02.06.2027 tarihinde başlamalı. |
| Seçilen plandan hesaplanan günlerin (resmî tatiller çıkarılır) belgeyle uyuşması | Formda staj gün sayısı 25 yazıyor, ancak seçtiğiniz plana göre 20 iş günü var. |
| Asgari staj süresi | Staj süresi en az 20 iş günü olmalı. |
| Mühendis sayısı en az 1; 5'in altındaysa mezun olunan bölüm sorulur | Mühendis sayısı 5'in altında; mühendisin mezun olduğu bölümü belirtin. (uyarı) |
| Sağlık yardım statüsünde tek seçim, 25 yaş notu | … 25 yaş ve üstü öğrenciler sağlık yardım statüsünde 6 numaralı seçeneği işaretler. (uyarı) |
| Yurtdışı / ücretli staj yükümlülükleri | Ücretli stajda staj bitiminde EK-18 … dekontla birlikte komisyona teslim edilmelidir. (uyarı) |
| İşveren kısmı kaşe ve imzalı; öğrenci ve danışman onay kısımları boş | Öğrenci onay kısmı boş bırakılmalı. |
| Okuma güveni (PaddleOCR / TrOCR ile okunan belgelerde) | 'Staj yeri adı' el yazısından düşük güvenle (%42) okundu; değeri kontrol edin … (uyarı) |

Hatalar formun onaylanmasını engeller. Uyarılar ise yalnızca bilgilendirme amaçlıdır.

**Okunabilen belgeler:** Word, PDF, JPEG ve PNG yüklenebilir; diğer türler reddedilir. Okuyucu dosya türüne göre
otomatik seçilir:

| Belge | Okuyucu |
|-------|---------|
| Bilgisayarda doldurulup PDF kaydedilmiş Ek-16 | PDF tablo hücreleri (pdfplumber) |
| Word (.docx) | Word tabloları ve onay kutusu denetimleri (python-docx) |
| Taranmış PDF, JPEG, PNG, içine taranmış sayfa yapıştırılmış Word | Öğrencinin yüklerken seçtiği tarama okuyucusu: PaddleOCR ya da (KVKK onayıyla) Gemini; seçim yoksa `SCAN_READER` (PaddleOCR varsayılan, Gemini ya da TrOCR) |
| Eski Word (.doc) | Okunamaz; .docx ya da PDF olarak kaydetmesi istenir |

**PaddleOCR okuyucu (varsayılan):** Tanıma modeli tek satır okuduğu için sayfa önce boş Ek-16 şablonuna
hizalanır (ORB + RANSAC homografi), her alanın hücresi kırpılır, şablonun basılı çizgileri silinir, boş hücreler
elenir ve satırlar bölütlenir. Satırlar toplu olarak PaddleOCR'ın PP-OCRv6 tanıma modeline verilir (çok dilli
model; ş, ğ, ı, İ gibi Türkçe karakterleri içerir). Okunan metin alan türüne göre düzeltilir (rakam karışıklıkları,
tarih/telefon biçimi, öğrencinin kaydıyla sözlük destekli Türkçe karakter düzeltmesi). Onay kutuları, kaşe/imza ve
onay kısımları mürekkep yoğunluğundan anlaşılır. Belge sunucudan dışarı çıkmaz. PaddleOCR'ın kendi çalışma ortamı
PaddlePaddle Python 3.14'ü desteklemediği için aynı modellerin ONNX hâli RapidOCR + ONNX Runtime ile çalıştırılır.
Güven puanı karakter olasılıklarının ortalamasıdır ve yanlış okunan alanlarda bile yüksek çıkabildiği için
"kontrol edin" eşiği PaddleOCR'a ayrı ayarlanmıştır (`PADDLEOCR_LOW_CONFIDENCE`, 0,85). El yazısında '@' işareti
çoğu zaman 'D', 'B', 'O' okunduğu için e-posta hücrelerinde '@' okunmamışsa modelin bütün karakter olasılıklarından
'@'ın en olası yeri aranır (kısıtlı CTC kod çözme, `readers/ocr/ctc.py`); model '@' görmüyorsa zorlanmaz.

**Okuma yöntemi seçimi:** Öğrenci taranmış/fotoğraflanmış belge için yükleme ekranında PaddleOCR (sunucuda okunur)
ya da Gemini (el yazısında daha doğru) seçer. Gemini yalnızca `GEMINI_API_KEY` tanımlıysa sunulur ve seçilirse
belgenin Google'a gönderilmesine açık rıza kutusu işaretlenmeden yükleme yapılamaz (sunucu da denetler; onay anı
`Document.external_consent_at` alanına kaydedilir). Seçim belgeye kaydedilir (`Document.scan_reader`); metin katmanlı
PDF ve Word tablosu seçimden bağımsız doğrudan okunur. Gemini geçici olarak kullanılamazsa (429 kota, 5xx yoğunluk,
zaman aşımı, bağlantı hatası) belge `SCAN_FALLBACK_READER` (varsayılan paddleocr) ile okunur ve denetim raporuna
"Gemini ile okunamadı, PaddleOCR ile okundu" uyarısı eklenir (`readers/fallback.py`); belge Ek-16 değilse ya da anahtar
geçersizse yedeğe geçilmez, hata olduğu gibi raporlanır.

**Gemini okuyucu (`SCAN_READER=gemini`):** Belge, Gemini'nin `generateContent` ucuna gönderilir; model formdaki değerleri
sabit bir JSON şemasına göre ham metin olarak döndürür (tahmin etmemesi, boş alanı boş bırakması istenir). Ham
metinler PDF/Word okuyucularıyla aynı ayrıştırıcılardan geçer, yani denetim kuralları değişmez. Görüntüden okunan
belgede ad/adres gibi alanlarda küçük harf hatalarına veri setiyle karşılaştırırken pay tanınır. Kota (429) ya da
yoğunluk (503) hatasında kendiliğinden tekrar denenmez (ücretsiz katmanda her deneme kotadan düşer); belge yedek
okuyucuyla (PaddleOCR) okunur. **KVKK:** belge içeriği (kimlik no, adres, telefon) Google'a gönderilir. Ücretsiz
katmanda Google gönderilen veriyi ürünlerini geliştirmek için kullanabilir; gerçek öğrenci verisiyle kullanmadan
önce kurum onayı ve ücretli katman gerekir. Denemeler kurgusal veriyle yapılmıştır.

**TrOCR (`SCAN_READER=trocr`):** PaddleOCR ile aynı işlem hattını kullanır; yalnızca satır tanıyıcısı
Microsoft TrOCR'dır (`PaddleOcrFormReader`, `OcrFormReader`'dan türer).

Aynı sentetik el yazısı örneklerinde (3 el yazısı taraması + 1 bilgisayarla doldurulmuş formun görüntüsü,
toplam 108 alan) ölçülen doğruluk: PaddleOCR PP-OCRv6 small 76/108 (form başına ~1 sn), medium 82/108 (~1 sn),
TrOCR-small 55/108 (~10 sn). Hataların çoğu Türkçe karakterler (ı→i, ş→s) ve e-postadaki `@` işaretidir.

## Teknolojiler

| Katman | Teknoloji |
|--------|-----------|
| Backend | Python, Django 6.1, Django REST Framework, JWT (simplejwt) |
| PDF / Word okuma | pdfplumber (tablo hücreleri), python-docx |
| Tarama okuma | PaddleOCR PP-OCRv6 (RapidOCR + ONNX Runtime), OpenCV; seçenek: Google Gemini (REST), Microsoft TrOCR (transformers + PyTorch) |
| Ek-17 ve raporlar | lxml: fakültenin Excel şablonunun XML'i doğrudan doldurulur, şablon aslına uygun kalır; Excel raporu openpyxl |
| Google Form | urllib (formun herkese açık sayfası ve formResponse adresi) |
| Frontend | React 19, Vite, React Router, axios |
| Veritabanı | Geliştirmede SQLite, üretimde PostgreSQL |
| Test | pytest, pytest-django |

## Nesne yönelimli tasarım

Proje, nesne yönelimli programlamanın dört ilkesini kodda açıkça gösterecek şekilde kurgulandı:

- **Soyutlama:** `DocumentReader` belgenin nasıl okunduğunu gizler. `BaseValidator` her kuralın iç
  mantığını gizler. `DocumentPolicy` rol bazlı erişimi gizler. `TextRecognizer` OCR modelini, `FormGateway`
  form sağlayıcısını, `Dispatcher` işin nerede çalıştığını, `Ek17Exporter` çıktı biçimini gizler.
- **Kalıtım:** `BaseValidator → FieldFormatValidator → TurkishIdValidator / ForeignIdValidator / EmailFormatValidator /
  PhoneFormatValidator / AddressFormatValidator` hiyerarşisi kuruldu. Ayrıca `RolePermission → IsStudent / IsAdmin`,
  `DocumentReader → PdfFormReader / DocxFormReader / OcrFormReader (→ PaddleOcrFormReader) / GeminiFormReader / AutoDocumentReader / MockDocumentReader`.
- **Çok biçimlilik:** `ValidationEngine` tüm kuralları aynı `validate()` çağrısıyla çalıştırır.
  `AutoDocumentReader` dosya türüne göre okuyuculardan birine `read_bytes()` ile devreder. OCR okuyucusu
  `TextRecognizer` arayüzü üzerinden `PaddleOcrRecognizer` ya da `TrOcrRecognizer` ile çalışır; testlerde sabit yanıtlı tanıyıcı, `BackgroundDispatcher` yerine `InlineDispatcher` kullanılır.
  `NationalIdValidator` uyruğa göre T.C. ya da yabancı kimlik kuralını çalıştırır. Öğrenci ve yönetici
  politikaları aynı arayüzü farklı kurallarla uygular.
- **Kapsülleme:** Belgenin statüsü yalnızca izin verilen geçişlerle değişir; model kuralı atlayan
  değişikliği reddeder. Denetim sonucundaki bulgu listesi dışarıdan değiştirilemez.


## Kurulum

Gereksinimler: Python 3.12+, Node.js 20+.

### Backend

```bash
cd backend
python -m venv .venv              # Windows: py -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu   # yalnızca SCAN_READER=trocr için
pip install -r requirements.txt
cp .env.example .env              # DJANGO_SECRET_KEY değerini doldurun
python manage.py migrate
python manage.py seed_demo        # örnek öğrenci listesi + demo hesaplar (yalnızca geliştirme)
python manage.py runserver
```

Taranmış belgeler varsayılan olarak PaddleOCR ile okunur; PP-OCRv6 small modeli `rapidocr` paketine gömülü
geldiği için ek indirme gerekmez. `PADDLEOCR_MODEL_TYPE=medium` seçilirse ilk taranmış belgede ~77 MB'lık model
indirilir. `SCAN_READER=gemini` için `.env`'ye `GEMINI_API_KEY` girilmelidir (Google AI Studio). `SCAN_READER=trocr`
seçilirse ilk taranmış belge geldiğinde TrOCR modeli Hugging Face'ten indirilir (`OCR_MODEL`, varsayılan
`microsoft/trocr-small-handwritten`, ~250 MB) ve önbelleğe alınır. İnternetsiz bir makinede model klasörü
önceden indirilip `OCR_MODEL` yerel yol olarak verilebilir. NVIDIA GPU ve CUDA'lı torch varsa
`OCR_DEVICE=auto` GPU'yu kullanır.

Windows'ta Akıllı Uygulama Denetimi (Smart App Control) açıksa çok yeni çıkmış torch sürümlerinin DLL'i
engellenebilir ("Uygulama Denetimi ilkesi bu dosyayı engelledi"); bu yüzden OCR paketleri denenmiş sürümlere
sabitlendi (onnxruntime 1.31.1, torch 2.14.1, sentencepiece 0.2.1; bkz. `requirements.txt`).

### Frontend

```bash
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

### Demo hesapları

| Rol | E-posta | Şifre |
|-----|---------|-------|
| Yönetici | admin@staj.local | Admin.12345 |
| Öğrenci | ayse@ogrenci.edu.tr | Ogrenci.12345 |

Denemek için `deneme-verisi/` klasöründe veri seti ve her kural için ayrı Ek-16 senaryoları var;
adımlar ve beklenen sonuçlar `deneme-verisi/README.md` içinde. El yazısı benzeri taranmış örnek üretmek için:
`python readers/tests/fixtures/make_scans.py <klasör>` (Windows yazı tipleri gerekir).

### Google Form

Formda şu sorular (kısa yanıt, paragraf ya da tarih türünde) bulunmalı; başlıklar büyük/küçük harf ve Türkçe
karakter farkı gözetilmeden eşleştirilir: **Öğrenci Numarası, Adı Soyadı, T.C. Kimlik No, Bölümü, E-posta Adresi,
Telefon No, Staj Yeri Adı, Staj Başlama Tarihi, Staj Bitiş Tarihi, Staj Gün Sayısı, Öğretim Yılı.** Form
herkese açık olmalı (oturum açma, kuruluşla sınırlama ve doğrulanmış e-posta toplama kapalı). Öğrenci formun
"Gönder > bağlantı" adresini (`docs.google.com/forms/d/e/.../viewform` ya da `forms.gle/...`) girer.

### Testler

```bash
cd backend && pytest
cd frontend && npm run lint && npm run build
```

## API

Tüm yanıtlar JSON biçimindedir. Hatalar her zaman `{"detail": "...", "errors": {alan: [mesajlar]} | null}` biçiminde döner.

| Metot | Yol | Kim | Açıklama |
|-------|-----|-----|----------|
| POST | `/api/auth/login/` | herkes | `{email, password}` → `{access, refresh}`; 5 hatalı denemede 1 dakika kilit (423) |
| POST | `/api/auth/logout/` | giriş yapmış | kullanıcının tüm token'larını geçersiz kılar |
| POST | `/api/auth/refresh/` | herkes | erişim token'ını yeniler |
| POST | `/api/auth/register/` | herkes | öğrenci kaydı (numara öğrenci listesinde olmalı) |
| GET | `/api/auth/me/` | giriş yapmış | oturumdaki kullanıcı |
| GET | `/api/documents/?status=&exclude_status=&q=&department=&read_method=&form_status=&uploaded_from=&uploaded_to=&start_from=&start_to=&ordering=` | öğrenci: kendi, yönetici: tümü | belge listesi |
| POST | `/api/documents/` | öğrenci | Ek-16 yükle (multipart `file`, `plan_start`, `plan_end`, `plan_weekdays`) |
| GET | `/api/documents/{id}/` | sahibi / yönetici | detay, okunan bilgiler, rapor geçmişi |
| POST | `/api/documents/{id}/reupload/` | öğrenci | Hatalı/Eksik belgeyi plan bilgisiyle yeniden yükle |
| POST | `/api/documents/{id}/engineer-department/` | öğrenci | `{engineer_department}` mühendisin mezun olduğu bölüm |
| GET | `/api/documents/{id}/download/` | sahibi / yönetici | dosyayı indir |
| DELETE | `/api/documents/{id}/` | sahibi (Tamamlandı değilse) / yönetici | sil |
| PATCH | `/api/documents/{id}/` | yönetici | `{admin_note}` |
| POST | `/api/documents/{id}/complete/` | yönetici | Onaylandı → Tamamlandı (Google Form'a gönderim başlar) |
| PUT | `/api/documents/{id}/google-form/` | sahibi / yönetici | `{form_url}` doğrular ve kaydeder; geçersizse 400 |
| POST | `/api/documents/{id}/google-form/submit/` | yönetici | tamamlanan belgeyi forma şimdi (yeniden) gönder |
| GET | `/api/documents/stats/?filtreler` | yönetici | statü/bölüm/hata/OCR istatistikleri |
| GET | `/api/documents/google-forms/?filtreler` | yönetici | Google Form kayıtları ve forma gönderilen yanıtlar |
| GET | `/api/documents/report/?filtreler` | yönetici | filtrelenmiş başvuruların Excel raporu |
| GET | `/api/documents/scan-readers/` | öğrenci | yüklemede sunulan tarama okuyucuları (PaddleOCR, anahtar varsa Gemini) |
| GET | `/api/exports/ek17/?ids=&department=` | yönetici | tamamlanan belgelerden Ek-17 (xlsx) |
| POST | `/api/documents/{id}/reject/` | yönetici | `{note}` ile geri çevir |
| GET | `/api/students/?q=` | yönetici | öğrenci listesi |
| POST | `/api/students/import/` | yönetici | CSV içe aktar |
| POST | `/api/students/` | yönetici | tek öğrenci ekle |
| PATCH | `/api/students/{id}/` | yönetici | öğrenci kaydını düzelt |
| GET | `/api/students/me/` | öğrenci | kendi profili |

## Klasör yapısı

```
backend/
  config/            ayarlar, URL'ler, JSON hata biçimi
  accounts/          kullanıcı, roller (ROLE_STUDENT, ROLE_ADMIN), izin sınıfları
  students/          öğrenci profili, CSV içe aktarma, tek öğrenci ekleme
  documents/         belge modeli, statü akışı, erişim politikaları, servisler, staj günü hesabı,
                     arka plan işleme, filtreler, yönetici raporları
  validation/        denetim kuralları, denetim motoru, rapor
  readers/           belge okuyucular: PDF, Word, otomatik seçici, şablonlar (templates/)
  readers/gemini.py  Gemini tarama okuyucusu (öğrenci seçerse)
  readers/fallback.py Gemini kullanılamazsa PaddleOCR'a geçen bileşik okuyucu
  readers/ocr/       PaddleOCR / TrOCR: şablon, hizalama, görüntü işleme, tanıyıcı, kısıtlı CTC, son işlem, OCR okuyucu
  internship_forms/  Google Form doğrulama ve otomatik doldurma
  exports/           Ek-17 Excel üretimi (templates/ek17_sablon.xlsx)
frontend/src/
  api/               axios istemcisi, token yenileme
  auth/              oturum yönetimi, korumalı sayfalar
  pages/student/     öğrenci sayfaları
  pages/admin/       yönetici sayfaları
  components/        ortak bileşenler
deneme-verisi/       elle deneme için veri seti ve Ek-16 senaryoları
```
