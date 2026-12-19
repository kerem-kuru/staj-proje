"""Boş Ek-16 şablonu: taranan sayfaların hizalanacağı referans görüntü ve hücre konumları.

Şablon PDF'i (readers/templates/ek16_bos.pdf) bir kez sabit çözünürlükte görüntüye çevrilir.
Hücre konumları aynı PDF'in tablolarından (`pdf_form.page_layout`) PDF puanı cinsinden
alınır ve piksele çevrilir. Böylece "hangi alan nerede" bilgisi elle girilmez; şablondan
otomatik çıkarılır.
"""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import pdfplumber

from ..form_layout import Bbox, Ek16Layout
from ..pdf_form import page_layout
from .imaging import binarize

TEMPLATE_PDF = Path(__file__).resolve().parent.parent / "templates" / "ek16_bos.pdf"
RENDER_DPI = 200  # A4 sayfa ~1654 x 2339 piksel; el yazısı için yeterli, TrOCR girişi 384 piksel


@dataclass(frozen=True)
class FormTemplate:
    gray: np.ndarray  # şablonun gri tonlu görüntüsü
    ink_mask: np.ndarray  # şablonun basılı mürekkebi (çizgi + etiket), biraz kalınlaştırılmış; 255 = mürekkep
    layout: Ek16Layout
    scale: float  # 1 PDF puanı kaç piksel

    @property
    def size(self) -> tuple[int, int]:
        height, width = self.gray.shape[:2]
        return width, height

    def to_pixels(self, bbox: Bbox, inset: float = 0.0) -> tuple[int, int, int, int]:
        """PDF puanı cinsinden kutuyu piksel kutusuna çevirir; `inset` puan kadar içeri daraltır."""
        x0, top, x1, bottom = bbox
        return (
            int(round((x0 + inset) * self.scale)),
            int(round((top + inset) * self.scale)),
            int(round((x1 - inset) * self.scale)),
            int(round((bottom - inset) * self.scale)),
        )


@lru_cache(maxsize=1)
def load_template() -> FormTemplate:
    with pdfplumber.open(TEMPLATE_PDF) as pdf:
        page = pdf.pages[0]
        layout = page_layout(page)
        rendered = page.to_image(resolution=RENDER_DPI).original.convert("L")
    gray = np.array(rendered)
    # Şablonun kendi yazısı/çizgisi: taranan belgede bunlar "kullanıcının yazdığı" sayılmamalı.
    # Hizalama birkaç piksel kayabileceği için maske genişletilir.
    ink = binarize(gray)
    ink_mask = cv2.dilate(ink, np.ones((5, 5), np.uint8), iterations=1)
    return FormTemplate(gray=gray, ink_mask=ink_mask, layout=layout, scale=RENDER_DPI / 72)
