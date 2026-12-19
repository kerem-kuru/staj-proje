"""El yazısı benzeri yazı tipiyle doldurulmuş Ek-16'yı "taranmış/fotoğraflanmış" görüntüye çevirir.

OCR (TrOCR) okuyucusunu denemek için yapay örnek üretir: form el yazısı benzeri bir yazı tipiyle
(Windows: Ink Free / Segoe Print) doldurulur, görüntüye çevrilir, ardından gerçek bir taramayı
andırması için hafifçe döndürülür, perspektif bozulması, gürültü ve JPEG sıkıştırması eklenir.
Gerçek el yazısının yerini tutmaz; hizalama, hücre kırpma, boş alan ve kaşe tespitini sınar.

    python readers/tests/fixtures/make_scans.py [hedef_klasör]
"""
import io
import sys
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium

from make_samples import VALUES, build_filled

HERE = Path(__file__).parent
HANDWRITING_FONTS = {
    "inkfree": "C:/Windows/Fonts/Inkfree.ttf",
    "segoeprint": "C:/Windows/Fonts/segoepr.ttf",
}
BLUE_PEN = (0.05, 0.12, 0.55)


def render(pdf_bytes: bytes, dpi: int = 150) -> np.ndarray:
    pdf = pdfium.PdfDocument(pdf_bytes)
    image = pdf[0].render(scale=dpi / 72).to_pil().convert("RGB")
    pdf.close()
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def distort(image: np.ndarray, angle: float = 1.5, perspective: float = 0.015, seed: int = 7) -> np.ndarray:
    """Döndürme + perspektif + aydınlatma farkı + gürültü: elde çekilmiş fotoğraf/tarama benzetimi."""
    rng = np.random.default_rng(seed)
    height, width = image.shape[:2]
    pad = int(0.04 * width)
    image = cv2.copyMakeBorder(image, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(235, 235, 230))
    height, width = image.shape[:2]
    rotation = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
    image = cv2.warpAffine(image, rotation, (width, height), borderValue=(235, 235, 230))
    shift = perspective * width
    src = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    dst = np.float32([[shift, 0], [width - shift * 0.4, shift * 0.6], [width, height], [0, height - shift * 0.5]])
    image = cv2.warpPerspective(image, cv2.getPerspectiveTransform(src, dst), (width, height), borderValue=(235, 235, 230))
    gradient = np.linspace(0.88, 1.0, width, dtype=np.float32)[None, :, None]
    noisy = image.astype(np.float32) * gradient + rng.normal(0, 6, image.shape)
    return np.clip(noisy, 0, 255).astype(np.uint8)


def to_jpeg(image: np.ndarray, quality: int = 80) -> bytes:
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    assert ok
    return buffer.tobytes()


def build_scan(values=VALUES, font: str = "inkfree", **options) -> bytes:
    pdf = build_filled(values, font=HANDWRITING_FONTS[font], font_size=9, ink=BLUE_PEN, **options)
    return to_jpeg(distort(render(pdf)))


def build_scanned_pdf(values=VALUES, font: str = "segoeprint", **options) -> bytes:
    """Taranmış PDF: sayfanın tamamı tek bir görüntüdür, metin katmanı yoktur."""
    from PIL import Image

    pdf = build_filled(values, font=HANDWRITING_FONTS[font], font_size=9, ink=BLUE_PEN, **options)
    image = Image.fromarray(cv2.cvtColor(distort(render(pdf), angle=-1.0, seed=11), cv2.COLOR_BGR2RGB))
    out = io.BytesIO()
    image.save(out, format="PDF", resolution=150)
    return out.getvalue()


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    (target / "ek16_el_yazisi.jpg").write_bytes(build_scan())
    (target / "ek16_taranmis.pdf").write_bytes(build_scanned_pdf())
    print(f"Yazıldı: {target}")
