"""Görüntü işleme yardımcıları: sayfayı açma, ikilileştirme, hücre temizleme, satır bölütleme.

Tüm fonksiyonlar numpy dizileriyle çalışır; gri tonlu görüntüde 0 = siyah, 255 = beyaz.
İkili (binary) görüntülerde 255 = mürekkep, 0 = boş kâğıt.
"""
import io
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps

from ..base import ReaderError

MAX_SIDE = 3500  # çok büyük telefon fotoğrafları bu boyuta küçültülür
PDF_RENDER_DPI = 200


def load_page_image(content: bytes, filename: str) -> np.ndarray:
    """Yüklenen dosyanın ilk sayfasını gri tonlu görüntü olarak döndürür (PDF, PNG, JPEG)."""
    if filename.lower().endswith(".pdf"):
        image = _render_pdf_page(content)
    else:
        try:
            image = Image.open(io.BytesIO(content))
            image = ImageOps.exif_transpose(image)  # telefonla çekilen fotoğrafın yönü
        except Exception as exc:  # Pillow bozuk görüntüde farklı hatalar fırlatır
            raise ReaderError("Görüntü dosyası açılamadı; dosya bozuk olabilir.") from exc
    gray = np.array(image.convert("L"))
    longest = max(gray.shape)
    if longest > MAX_SIDE:
        factor = MAX_SIDE / longest
        gray = cv2.resize(gray, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    return gray


def _render_pdf_page(content: bytes) -> Image.Image:
    import pypdfium2 as pdfium  # pdfplumber'ın bağımlılığı

    try:
        pdf = pdfium.PdfDocument(content)
    except Exception as exc:
        raise ReaderError("Belge PDF olarak açılamadı; dosya bozuk olabilir.") from exc
    try:
        if len(pdf) == 0:
            raise ReaderError("Belgede sayfa bulunamadı.")
        return pdf[0].render(scale=PDF_RENDER_DPI / 72).to_pil()
    finally:
        pdf.close()


def binarize(gray: np.ndarray) -> np.ndarray:
    """Uyarlamalı eşikleme: telefon fotoğraflarındaki gölge ve ışık farkından etkilenmez."""
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    return cv2.adaptiveThreshold(blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 15)


def user_ink(aligned_gray: np.ndarray, template_mask: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    """Kutudaki kullanıcı mürekkebi: şablonun basılı çizgi/etiketleri ve tozlar çıkarılmış ikili görüntü."""
    x0, y0, x1, y1 = _clip(box, aligned_gray.shape)
    ink = binarize(aligned_gray[y0:y1, x0:x1])
    ink[template_mask[y0:y1, x0:x1] > 0] = 0
    ink = _remove_ruling_lines(ink)
    return _remove_specks(ink)


def ink_ratio(ink: np.ndarray) -> float:
    return float(np.count_nonzero(ink)) / ink.size if ink.size else 0.0


@dataclass(frozen=True)
class TextLine:
    top: int
    bottom: int
    left: int
    right: int


def split_lines(ink: np.ndarray, min_height: int = 8) -> list[TextLine]:
    """Yatay izdüşüm profili ile satırları bulur.

    Her piksel satırındaki mürekkep miktarı toplanır; mürekkep olan ardışık satırlar bir
    metin satırı oluşturur. Aradaki küçük boşluklar (ğ, ş, İ gibi harflerin noktaları ve
    kuyrukları) birleştirilir, çok ince parçalar (gürültü) atılır.

    Satırlar sık yazıldığında 'İ'nin noktası ya da 'ğ'nin kuyruğu iki satırın arasını doldurur ve
    profil hiç sıfıra inmez. Bu yüzden her blok ayrıca "vadi" aranarak bölünür (_split_at_valleys).
    """
    profile = (ink > 0).sum(axis=1)
    threshold = max(1, int(ink.shape[1] * 0.002))
    rows = profile >= threshold
    runs: list[list[int]] = []
    start = None
    for y, filled in enumerate(rows):
        if filled and start is None:
            start = y
        elif not filled and start is not None:
            runs.append([start, y])
            start = None
    if start is not None:
        runs.append([start, len(rows)])

    merged: list[list[int]] = []
    gap = max(3, min_height // 2)
    for run in runs:
        if merged and run[0] - merged[-1][1] <= gap:
            merged[-1][1] = run[1]
        else:
            merged.append(run)

    split: list[list[int]] = []
    for run in merged:
        split.extend(_split_at_valleys(profile, run[0], run[1], min_height))

    lines: list[TextLine] = []
    for top, bottom in split:
        if bottom - top < min_height:
            continue
        columns = np.flatnonzero((ink[top:bottom] > 0).any(axis=0))
        lines.append(TextLine(top, bottom, int(columns[0]), int(columns[-1]) + 1))
    return lines


def _split_at_valleys(profile: np.ndarray, top: int, bottom: int, min_height: int) -> list[list[int]]:
    """Bloğu, profilin tepe değerinin %15'ine kadar düştüğü en derin satırdan ikiye böler (özyinelemeli).

    Bölmenin geçerli olması için iki parça da en az `min_height` yüksekliğinde olmalı ve her birinde
    profil tepe değerin yarısına ulaşmalı (gerçek bir yazı satırı). Tek satırın içinde (ör. büyük harf
    ile küçük harf bölgesi arasında) profil bu kadar düşmediği için tek satır bölünmez.
    """
    segment = profile[top:bottom].astype(float)
    if len(segment) < 2 * min_height:
        return [[top, bottom]]
    smooth = np.convolve(segment, np.ones(3) / 3, mode="same")
    peak = smooth.max()
    best, best_value = None, peak * 0.15
    for y in range(min_height, len(segment) - min_height):
        if smooth[y] <= best_value and smooth[:y].max() >= peak * 0.5 and smooth[y:].max() >= peak * 0.5:
            best, best_value = y, smooth[y]
    if best is None:
        return [[top, bottom]]
    return _split_at_valleys(profile, top, top + best, min_height) + _split_at_valleys(profile, top + best, bottom, min_height)


def crop_line(cell_gray: np.ndarray, ink: np.ndarray, line: TextLine, pad: int = 6) -> Image.Image:
    """TrOCR'a verilecek satır görüntüsü: şablon izleri beyaza boyanmış, kenarlarına boşluk eklenmiş."""
    cleaned = np.full_like(cell_gray, 255)
    keep = cv2.dilate(ink, np.ones((3, 3), np.uint8)) > 0
    cleaned[keep] = cell_gray[keep]
    height, width = cleaned.shape
    top, bottom = max(0, line.top - pad), min(height, line.bottom + pad)
    left, right = max(0, line.left - pad), min(width, line.right + pad)
    crop = cleaned[top:bottom, left:right]
    crop = cv2.copyMakeBorder(crop, pad, pad, pad * 2, pad * 2, cv2.BORDER_CONSTANT, value=255)
    return Image.fromarray(crop).convert("RGB")


def _clip(box: tuple[int, int, int, int], shape: tuple[int, ...]) -> tuple[int, int, int, int]:
    height, width = shape[:2]
    x0, y0, x1, y1 = box
    return max(0, x0), max(0, y0), min(width, x1), min(height, y1)


def _remove_ruling_lines(ink: np.ndarray) -> np.ndarray:
    """Hizalamadaki küçük kaymalar yüzünden maskeden taşan uzun yatay/dikey tablo çizgilerini siler."""
    height, width = ink.shape
    if height < 4 or width < 4:
        return ink
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, width // 3), 1)))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, height // 2))))
    return cv2.subtract(ink, cv2.bitwise_or(horizontal, vertical))


def _remove_specks(ink: np.ndarray, min_area: int = 6, min_dot_area: int = 2, reach: int = 4) -> np.ndarray:
    """Bağlı bileşen analizi: birkaç piksellik toz/gürültü lekelerini atar.

    Küçük yazıda nokta, virgül ve 'i' noktası da birkaç piksellik bir lekedir; bunlar silinirse
    'ornek.com.tr' -> 'ornekcomtr', 'Bilişim' -> 'Bılışım' okunur. Bu yüzden küçük bir leke, yazının
    (büyük bir bileşenin) `reach` piksel yakınındaysa korunur; yalnızca yazıdan uzakta tek başına duran
    tozlar ve tek piksellik gürültü atılır. Boş hücrede büyük bileşen olmadığı için boş alan tespiti etkilenmez.
    """
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    areas = stats[:, cv2.CC_STAT_AREA]
    keep = areas >= min_area
    keep[0] = False  # 0 = arka plan
    small = (areas >= min_dot_area) & ~keep
    small[0] = False
    if small.any() and keep.any():
        size = 2 * reach + 1
        near_text = cv2.dilate(keep[labels].astype(np.uint8), np.ones((size, size), np.uint8)) > 0
        touching = np.unique(labels[near_text & small[labels]])
        keep[touching] = True
    return np.where(keep[labels], 255, 0).astype(np.uint8)
