"""Taranan/fotoğraflanan sayfayı boş Ek-16 şablonuna hizalama.

Algoritma (özellik tabanlı görüntü çakıştırma):
  1. Her iki görüntüde ORB anahtar noktaları ve ikili tanımlayıcıları çıkarılır.
  2. Tanımlayıcılar Hamming uzaklığıyla eşleştirilir; Lowe oran testi (en iyi eşleşme ikinciden
     belirgin şekilde iyi olmalı) belirsiz eşleşmeleri eler.
  3. Kalan eşleşmelerden RANSAC ile 3x3 homografi matrisi kestirilir. RANSAC, rastgele 4'lü
     nokta kümeleriyle model kurup en çok noktanın uyduğu modeli seçer; yanlış eşleşmeler
     (aykırı değerler) böylece dışarıda kalır.
  4. Sayfa bu matrisle şablonun koordinat düzlemine çevrilir (perspektif dönüşümü). Böylece
     eğik çekilmiş, döndürülmüş ya da farklı ölçekte taranmış sayfa şablonla üst üste oturur.
  5. Hizalanan sayfa ile şablonun basılı kısımları karşılaştırılır (benzerlik puanı); puan
     düşükse yüklenen görüntü Ek-16 sayılmaz.
  6. Puan iyi ama kusursuz değilse (ORB eşleşmeleri sayfanın bir bölgesinde toplanınca uzak köşeler
     birkaç piksel kayar) ECC (Enhanced Correlation Coefficient) ile ince hizalama yapılır: şablon ile
     sayfa arasındaki korelasyonu en büyütecek homografi yinelemeli olarak bulunur. İyileştirme ancak
     puanı artırırsa kullanılır.
  7. İnce hizalamadan sonra da puan yeterince yüksek değilse hücreler güvenle kırpılamaz: kayan şablon
     çizgileri ve etiketleri "öğrencinin yazısı" sanılır (ör. onay kutusu dolu görünür). Bu durumda
     belge tahmin yürütülerek okunmaz, net bir fotoğraf istenir.
"""
from dataclasses import dataclass

import cv2
import numpy as np

from ..base import ReaderError
from .imaging import binarize
from .template import FormTemplate

NOT_ALIGNED_MESSAGE = (
    "Görüntü Ek-16 formuyla eşleştirilemedi. Formun tamamının, düz ve net biçimde tarandığından "
    "veya fotoğraflandığından emin olun. Sistem yalnızca Ek-16 işler."
)
POOR_ALIGNMENT_MESSAGE = (
    "Görüntü Ek-16 olarak tanındı ama form alanları güvenilir biçimde hizalanamadı. Sayfayı düz bir "
    "zeminde, tam karşıdan, gölgesiz ve net çekip yeniden yükleyin."
)


@dataclass(frozen=True)
class AlignmentResult:
    image: np.ndarray  # şablon boyutunda hizalanmış gri görüntü
    inliers: int  # RANSAC'ın kabul ettiği eşleşme sayısı
    similarity: float  # şablonun basılı kısımlarının hizalanan sayfada bulunma oranı (0-1)


class FormAligner:
    MIN_GOOD_MATCHES = 30
    MIN_INLIERS = 25
    MIN_SIMILARITY = 0.45  # altı: görüntü Ek-16 değil
    REFINE_BELOW = 0.95  # altı: ECC ile ince hizalama denenir
    MIN_ALIGNED_SIMILARITY = 0.90  # ince hizalamadan sonra da altıysa hücreler güvenilir kırpılamaz
    RATIO = 0.75
    FEATURES = 8000

    def align(self, scan: np.ndarray, template: FormTemplate) -> AlignmentResult:
        width, height = template.size
        # Ölçek farkını azaltmak için önce sayfa şablon genişliğine getirilir.
        factor = width / scan.shape[1]
        resized = cv2.resize(scan, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC)

        orb = cv2.ORB_create(nfeatures=self.FEATURES, scaleFactor=1.2, nlevels=8)
        scan_points, scan_desc = orb.detectAndCompute(resized, None)
        tmpl_points, tmpl_desc = orb.detectAndCompute(template.gray, None)
        if scan_desc is None or tmpl_desc is None or len(scan_points) < self.MIN_GOOD_MATCHES:
            raise ReaderError(NOT_ALIGNED_MESSAGE)

        matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        good = [
            pair[0]
            for pair in matcher.knnMatch(scan_desc, tmpl_desc, k=2)
            if len(pair) == 2 and pair[0].distance < self.RATIO * pair[1].distance
        ]
        if len(good) < self.MIN_GOOD_MATCHES:
            raise ReaderError(NOT_ALIGNED_MESSAGE)

        source = np.float32([scan_points[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
        target = np.float32([tmpl_points[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
        homography, mask = cv2.findHomography(source, target, cv2.RANSAC, 5.0)
        inliers = int(mask.sum()) if mask is not None else 0
        if homography is None or inliers < self.MIN_INLIERS or not _is_plausible(homography):
            raise ReaderError(NOT_ALIGNED_MESSAGE)

        aligned = cv2.warpPerspective(resized, homography, (width, height), flags=cv2.INTER_LINEAR, borderValue=255)
        similarity = _printed_similarity(aligned, template)
        if similarity < self.REFINE_BELOW:
            refined = self._refine(resized, homography, aligned, template)
            if refined is not None:
                refined_similarity = _printed_similarity(refined, template)
                if refined_similarity > similarity:
                    aligned, similarity = refined, refined_similarity
        if similarity < self.MIN_SIMILARITY:
            raise ReaderError(NOT_ALIGNED_MESSAGE)
        if similarity < self.MIN_ALIGNED_SIMILARITY:
            raise ReaderError(POOR_ALIGNMENT_MESSAGE)
        return AlignmentResult(aligned, inliers, similarity)

    @staticmethod
    def _refine(resized: np.ndarray, homography: np.ndarray, aligned: np.ndarray, template: FormTemplate,
                scale: float = 0.5) -> np.ndarray | None:
        """ECC ile ince hizalama, kabadan inceye iki adımda: önce yarım çözünürlükte (büyük kaymayı hızlı
        yakalar), sonra o sonuçtan başlayarak tam çözünürlükte (piksel altı düzeltme; yarım çözünürlük
        tek başına basılı harflerin kenarında şerit bırakıyordu). Bulunan düzeltme ilk homografiyle
        birleştirilip özgün görüntüye tek seferde uygulanır (iki kez örnekleme bulanıklığı olmasın)."""

        def ecc(reference: np.ndarray, image: np.ndarray, warp: np.ndarray, iterations: int) -> np.ndarray:
            blur = lambda x: cv2.GaussianBlur(x, (0, 0), 1.0).astype(np.float32)  # noqa: E731
            criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, iterations, 1e-6)
            _, found = cv2.findTransformECC(blur(reference), blur(image), warp.astype(np.float32),
                                            cv2.MOTION_HOMOGRAPHY, criteria, None, 3)
            return found.astype(np.float64)

        def shrink(image: np.ndarray) -> np.ndarray:
            return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

        to_small = np.diag([scale, scale, 1.0])
        try:
            coarse = ecc(shrink(template.gray), shrink(aligned), np.eye(3), 60)
            correction = ecc(template.gray, aligned, np.linalg.inv(to_small) @ coarse @ to_small, 25)
        except cv2.error:  # yakınsamadı
            return None
        width, height = template.size  # correction: şablon -> hizalanmış sayfa koordinatı
        return cv2.warpPerspective(resized, np.linalg.inv(correction) @ homography, (width, height),
                                   flags=cv2.INTER_LINEAR, borderValue=255)


def _is_plausible(homography: np.ndarray) -> bool:
    """Aşırı perspektif ya da ayna görüntüsü üreten matrisler hatalı eşleşmenin işaretidir."""
    linear = homography[:2, :2]
    determinant = float(np.linalg.det(linear))
    return 0.3 < determinant < 3.0 and abs(homography[2, 0]) < 1e-3 and abs(homography[2, 1]) < 1e-3


def _printed_similarity(aligned: np.ndarray, template: FormTemplate) -> float:
    """Şablonun basılı mürekkebinin (ince hâli) hizalanan sayfada da mürekkep olma oranı."""
    template_ink = binarize(template.gray) > 0
    page_ink = cv2.dilate(binarize(aligned), np.ones((5, 5), np.uint8)) > 0
    total = int(template_ink.sum())
    return float((template_ink & page_ink).sum()) / total if total else 0.0
