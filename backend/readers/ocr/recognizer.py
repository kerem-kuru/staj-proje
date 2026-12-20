"""Satır görüntüsünden metin tanıma (HTR/OCR).

`TextRecognizer` soyut arayüzdür; okuyucu yalnızca `recognize()` çağırır. Gerçek uygulama
Microsoft'un TrOCR modelidir (`TrOcrRecognizer`). Testlerde model indirmemek için sabit
yanıt veren `StaticRecognizer` kullanılır (çok biçimlilik).

TrOCR, bir Görüntü Transformer'ı (ViT/BEiT tabanlı kodlayıcı) ile bir metin Transformer'ını
(RoBERTa tabanlı kod çözücü) birleştiren uçtan uca bir modeldir:
  - Kodlayıcı satır görüntüsünü 384x384 boyutuna getirir, 16x16'lık yamalara böler ve her
    yamayı bir vektöre çevirir (görüntü "kelimeleri").
  - Kod çözücü bu vektörlere dikkat (cross-attention) ederek metni alt kelime (BPE token)
    parçaları hâlinde soldan sağa üretir.
Model tek satır okur; sayfadaki satırları bulmak okuyucunun görevidir.
"""
import logging
import math
import re
import threading
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image

from ..base import ReaderError
from .ctc import ctc_decode, force_character

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Recognition:
    text: str
    confidence: float  # modelin ürettiği token olasılıklarının geometrik ortalaması (0-1)


class TextRecognizer(ABC):
    name: str

    @abstractmethod
    def recognize(self, lines: Sequence[Image.Image]) -> list[Recognition]:
        """Her satır görüntüsü için tanınan metni döndürür (aynı sırayla)."""

    def recognize_fields(self, lines: Sequence[Image.Image], email_groups: Sequence[str | None]) -> list[Recognition]:
        """Alan bilgisiyle tanıma. `email_groups[i]`, i. satır bir e-posta hücresine aitse hücrenin adıdır
        (aynı hücrenin satırları aynı adı taşır), değilse None. Varsayılan: alan bilgisi kullanılmaz;
        kısıtlı kod çözme yapabilen tanıyıcılar (PaddleOCR) bunu geçersiz kılar."""
        return self.recognize(lines)


class StaticRecognizer(TextRecognizer):
    """Testler için: verilen metinleri sırayla döndürür, görüntüye bakmaz."""

    name = "static"

    def __init__(self, texts: Sequence[str] = (), confidence: float = 0.95) -> None:
        self._texts = list(texts)
        self._confidence = confidence
        self.calls = 0

    def recognize(self, lines: Sequence[Image.Image]) -> list[Recognition]:
        results = []
        for _ in lines:
            text = self._texts[self.calls] if self.calls < len(self._texts) else ""
            self.calls += 1
            results.append(Recognition(text, self._confidence))
        return results


class TrOcrRecognizer(TextRecognizer):
    """Hugging Face `transformers` ile TrOCR. Model ilk kullanımda bir kez yüklenir."""

    name = "trocr"

    def __init__(self, model_name: str, device: str = "auto", num_beams: int = 3, batch_size: int = 8) -> None:
        self._model_name = model_name
        self._device_setting = device
        self._num_beams = num_beams
        self._batch_size = batch_size
        self._lock = threading.Lock()
        self._processor: Any = None
        self._model: Any = None
        self._device: str = "cpu"

    @property
    def model_name(self) -> str:
        return self._model_name

    def _load(self) -> None:
        if self._model is not None:
            return
        try:
            import torch
            from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        except ImportError as exc:
            raise ReaderError("OCR bileşenleri (torch, transformers) kurulu değil.") from exc
        logger.info("TrOCR modeli yükleniyor: %s", self._model_name)
        try:
            self._processor = TrOCRProcessor.from_pretrained(self._model_name)
            model = VisionEncoderDecoderModel.from_pretrained(self._model_name)
        except OSError as exc:
            raise ReaderError("OCR modeli yüklenemedi; model dosyalarına ulaşılamıyor.") from exc
        if self._device_setting == "auto":
            self._device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self._device = self._device_setting
        self._model = model.to(self._device).eval()

    def recognize(self, lines: Sequence[Image.Image]) -> list[Recognition]:
        if not lines:
            return []
        import torch

        with self._lock:  # model aynı anda tek işi işler; arka plan işçisi de tektir
            self._load()
            results: list[Recognition] = []
            for start in range(0, len(lines), self._batch_size):
                batch = list(lines[start : start + self._batch_size])
                pixel_values = self._processor(images=batch, return_tensors="pt").pixel_values.to(self._device)
                with torch.inference_mode():
                    output = self._model.generate(
                        pixel_values,
                        max_new_tokens=64,
                        num_beams=self._num_beams,
                        early_stopping=self._num_beams > 1,
                        output_scores=True,
                        return_dict_in_generate=True,
                    )
                texts = self._processor.batch_decode(output.sequences, skip_special_tokens=True)
                confidences = self._confidences(output)
                results.extend(Recognition(text.strip(), conf) for text, conf in zip(texts, confidences, strict=True))
            return results

    def _confidences(self, output: Any) -> list[float]:
        """Her satır için seçilen token'ların log-olasılık ortalamasının üsteli.

        `compute_transition_scores` her adımda seçilen token'ın log olasılığını verir
        (ışın aramada ışın geçmişi `beam_indices` ile izlenir). Dolgu (pad) adımları sayılmaz.
        """
        scores = self._model.compute_transition_scores(
            output.sequences,
            output.scores,
            getattr(output, "beam_indices", None),
            normalize_logits=self._num_beams == 1,
        )
        pad_id = self._processor.tokenizer.pad_token_id
        generated = output.sequences[:, 1:]  # ilk token kod çözücünün başlangıç token'ı
        confidences: list[float] = []
        for row_scores, row_tokens in zip(scores, generated, strict=True):
            values = [
                float(score)
                for score, token in zip(row_scores, row_tokens, strict=False)
                if int(token) != pad_id and math.isfinite(float(score))
            ]
            confidences.append(math.exp(sum(values) / len(values)) if values else 0.0)
        return confidences


# '@'ın önünde ve arkasında adres karakteri olmalı ('@ogrenci...' ya da 'ali@' e-posta olamaz)
_EMAIL_AT = re.compile(r"[\w.\-]@\w")


def _email_like(text: str) -> bool:
    return bool(_EMAIL_AT.search(text))


class PaddleOcrRecognizer(TextRecognizer):
    """PaddleOCR'ın PP-OCR tanıma (rec) modeli; ONNX Runtime ile RapidOCR üzerinden çalışır.

    PaddleOCR'ın kendi çalışma ortamı (PaddlePaddle) Python 3.14'ü desteklemediği için aynı modellerin
    ONNX'e çevrilmiş hâli kullanılır. Yalnızca tanıma aşaması çalışır: metin bölgesi bulma (det) ve yön
    sınıflandırma (cls) gerekmez, çünkü satırları şablon hizalaması ve izdüşüm zaten çıkarır.

    PP-OCR tanıyıcısı (SVTR tabanlı) satır görüntüsünü 48 piksel yüksekliğe getirir, genişlik boyunca
    karakter olasılıkları üretir ve CTC kod çözme ile metne çevirir. Güven puanı, seçilen karakterlerin
    olasılık ortalamasıdır. PP-OCRv6 çok dilli modeli Türkçe karakterleri (ş, ğ, ı, İ ...) içerir;
    `small` modeli pakete gömülü gelir (indirme gerekmez), `tiny`/`medium` ilk kullanımda indirilir.
    """

    name = "paddleocr"
    # E-posta satırında '@' zorlamanın kabul edilen en büyük olasılık kaybı (bkz. ctc.force_character).
    # 10 el yazısı tarama ölçümünde '@' doğru yere konan satırlarda kayıp 1,3-4,6, yanlış yere konanlarda
    # 4,9 ve üstü çıktı; sınır aradadır. Daha büyük kayıpta '@' zorlanmaz, biçim hatası raporlanır.
    AT_SIGN_MAX_COST = 4.7

    def __init__(self, model_type: str = "small", version: str = "PP-OCRv6", lang: str = "tr", batch_size: int = 8) -> None:
        self._model_type = model_type
        self._version = version
        self._lang = lang
        self._batch_size = batch_size
        self._lock = threading.Lock()
        self._rec: Any = None

    @property
    def key(self) -> tuple[str, str, str]:
        return self._version, self._model_type, self._lang

    def _load(self) -> None:
        if self._rec is not None:
            return
        try:
            from rapidocr import RapidOCR
            from rapidocr.utils.typings import ModelType, OCRVersion
        except ImportError as exc:
            raise ReaderError("OCR bileşenleri (rapidocr, onnxruntime) kurulu değil.") from exc
        logger.info("PaddleOCR modeli yükleniyor: %s %s (%s)", self._version, self._model_type, self._lang)
        try:
            engine = RapidOCR(params={
                "Global.use_det": False,
                "Global.use_cls": False,
                "Global.log_level": "warning",
                "Rec.ocr_version": OCRVersion(self._version),
                "Rec.model_type": ModelType(self._model_type),
                "Rec.lang_type": self._lang,
                "Rec.rec_batch_num": self._batch_size,
            })
            # Toplu (batch) tanıma için RapidOCR'ın tanıma bileşeni doğrudan kullanılır
            # (RapidOCR.__call__ tek görüntü alır). rapidocr sürümü requirements.txt'de sabitlidir.
            self._rec = engine._load_rec_model()
        except (OSError, ValueError) as exc:
            raise ReaderError("OCR modeli yüklenemedi; model dosyalarına ulaşılamıyor.") from exc

    def recognize(self, lines: Sequence[Image.Image]) -> list[Recognition]:
        return [self._decode(table) for table in self._probabilities(lines)]

    def recognize_fields(self, lines: Sequence[Image.Image], email_groups: Sequence[str | None]) -> list[Recognition]:
        """E-posta hücresinde hiçbir satırda '@' okunmadıysa kısıtlı kod çözme ile '@' aranır; hücrenin
        satırlarından en düşük kayıplı olanına konur (hücrede tek '@' olmalı). Olasılıklar normal tanımayla
        aynı geçişten gelir: satırın '@' dışındaki karakterleri değişmez, model ikinci kez çalışmaz."""
        tables = self._probabilities(lines)
        results = [self._decode(table) for table in tables]
        groups: dict[str, list[int]] = {}
        for index, group in enumerate(email_groups):
            if group is not None:
                groups.setdefault(group, []).append(index)
        for indices in groups.values():
            if any("@" in results[i].text for i in indices):
                continue
            best: tuple[float, int, str] | None = None
            for i in indices:
                forced = force_character(tables[i], self._characters(), "@", self.AT_SIGN_MAX_COST, _email_like)
                if forced is not None and (best is None or forced[1] < best[0]):
                    best = (forced[1], i, forced[0])
            if best is not None:
                cost, i, text = best
                logger.info("E-posta satırında '@' kısıtlı kod çözmeyle bulundu (kayıp %.2f): %r -> %r",
                            cost, results[i].text, text.strip())
                results[i] = Recognition(text.strip(), results[i].confidence)
        return results

    def _characters(self) -> list[str]:
        return self._rec.postprocess_op.character

    def _decode(self, table: Any) -> Recognition:
        """Açgözlü CTC kod çözme; güven, seçilen karakterlerin olasılık ortalaması (RapidOCR ile aynı)."""
        import numpy as np

        path = table.argmax(axis=1)
        keep = (path != 0) & np.r_[True, path[1:] != path[:-1]]
        confidence = float(table.max(axis=1)[keep].mean()) if keep.any() else 0.0
        return Recognition(ctc_decode(path, self._characters()).strip(), round(confidence, 4))

    def _probabilities(self, lines: Sequence[Image.Image]) -> list[Any]:
        """Her satırın T x V karakter olasılık tablosu (dolgu dilimleri atılmadan).

        RapidOCR'ın toplu tanıması ile aynı yapılır: satırlar en/boy oranına göre sıralanır, `batch_size`lık
        gruplar hâlinde gruptaki en geniş satırın oranına göre ölçeklenip doldurulur ve ONNX oturumuna verilir.
        RapidOCR'ın kendi çağrısı yalnızca dilim başına en olası karakteri (argmax) döndürdüğü için oturum
        doğrudan çağrılır; kısıtlı kod çözme bütün olasılıklara ihtiyaç duyar.
        """
        if not lines:
            return []
        import cv2
        import numpy as np

        images = [cv2.cvtColor(np.asarray(line.convert("L")), cv2.COLOR_GRAY2BGR) for line in lines]
        tables: list[Any] = [None] * len(images)
        with self._lock:
            self._load()
            _, height, width = self._rec.rec_image_shape[:3]
            order = np.argsort([image.shape[1] / image.shape[0] for image in images])
            for begin in range(0, len(order), self._batch_size):
                group = order[begin : begin + self._batch_size]
                ratio = max([width / height] + [images[i].shape[1] / images[i].shape[0] for i in group])
                batch = np.stack([self._rec.resize_norm_img(images[i], ratio) for i in group]).astype(np.float32)
                for i, table in zip(group, self._rec.session(batch), strict=True):
                    tables[i] = table
        return tables


_shared_lock = threading.Lock()
_shared_paddle: PaddleOcrRecognizer | None = None


def shared_paddleocr(model_type: str, version: str, lang: str, batch_size: int) -> PaddleOcrRecognizer:
    """Model belleğe bir kez yüklenir ve tüm istekler arasında paylaşılır."""
    global _shared_paddle
    with _shared_lock:
        if _shared_paddle is None or _shared_paddle.key != (version, model_type, lang):
            _shared_paddle = PaddleOcrRecognizer(model_type, version, lang, batch_size)
        return _shared_paddle


_shared: TrOcrRecognizer | None = None


def shared_trocr(model_name: str, device: str, num_beams: int, batch_size: int) -> TrOcrRecognizer:
    """Model belleğe bir kez yüklenir ve tüm istekler arasında paylaşılır (yükleme birkaç saniye sürer)."""
    global _shared
    with _shared_lock:
        if _shared is None or _shared.model_name != model_name:
            _shared = TrOcrRecognizer(model_name, device, num_beams, batch_size)
        return _shared
