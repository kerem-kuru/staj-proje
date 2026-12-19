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
import threading
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image

from ..base import ReaderError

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


_shared: TrOcrRecognizer | None = None
_shared_lock = threading.Lock()


def shared_trocr(model_name: str, device: str, num_beams: int, batch_size: int) -> TrOcrRecognizer:
    """Model belleğe bir kez yüklenir ve tüm istekler arasında paylaşılır (yükleme birkaç saniye sürer)."""
    global _shared
    with _shared_lock:
        if _shared is None or _shared.model_name != model_name:
            _shared = TrOcrRecognizer(model_name, device, num_beams, batch_size)
        return _shared
