"""CTC kod çözme ve biçim kısıtlı kod çözme (PaddleOCR tanıma çıktısı için).

PP-OCR tanıyıcısı satırı soldan sağa T dilime böler ve her dilim için sözlükteki her karakterin olasılığını
üretir (T x V olasılık tablosu; 0. sütun 'boş' simgesidir). Açgözlü (greedy) CTC kod çözme her dilimde en
olası simgeyi seçer, art arda tekrarları birleştirir ve boşları atar: 'kk-aa-n' -> 'kan'.

El yazısındaki '@' işareti (yuvarlak, içinde 'a') çoğu dilimde en olası simge olamaz; 'D', 'B', 'O' ya da
'a' kazanır ve '@' ikinci-üçüncü sırada kalır. Ama e-posta alanında tam bir '@' bulunması gerektiği bilinir.
Kısıtlı kod çözme bu bilgiyi kullanır: açgözlü yoldan en az olasılık kaybıyla '@' içeren yolu arar. İki tür
değişiklik denenir:

  * değiştirme: açgözlü yolda okunan bir karakterin (ör. 'D') bütün dilimleri '@' olur
    ('kaan.polatDogrenci' -> 'kaan.polat@ogrenci');
  * ekleme: tek bir dilim (çoğunlukla 'boş') '@' olur ('tolga.erkorfez' -> 'tolga.er@korfez').

Kayıp = sum(log P(açgözlü simge) - log P('@')) değiştirilen dilimler üzerinden. Adaylar kayba göre sıralanır;
biçime uymayan okuma (ör. '@' satırın başında) atlanır. Kayıp bir sınırı aşarsa '@' zorlanmaz: o satırda model
'@' görmüyordur ve gerçekten '@' yazılmamış bir e-posta biçim hatası almalıdır.
"""
from collections.abc import Callable, Sequence

import numpy as np

BLANK = 0


def ctc_decode(path: Sequence[int], characters: Sequence[str]) -> str:
    """Dilim başına simge yolunu metne çevirir: art arda tekrarlar birleşir, boşlar atılır."""
    text, previous = [], BLANK
    for index in path:
        if index != previous and index != BLANK:
            text.append(characters[index])
        previous = index
    return "".join(text)


def greedy_path(probabilities: np.ndarray) -> np.ndarray:
    return probabilities.argmax(axis=1)


def force_character(
    probabilities: np.ndarray,
    characters: Sequence[str],
    required: str,
    max_cost: float,
    acceptable: Callable[[str], bool] = lambda text: True,
) -> tuple[str, float] | None:
    """`required` karakterini tam bir kez içeren ve `acceptable` olan en olası okumayı ve kaybını döndürür.

    Açgözlü okuma karakteri zaten içeriyorsa kayıp 0'dır. Kabul edilebilir en iyi değişikliğin kaybı
    `max_cost`u aşıyorsa None döner (zorlamak, modelin gördüğünü değil bizim beklediğimizi yazmak olurdu).
    """
    target = characters.index(required)
    path = greedy_path(probabilities)
    if target in path:
        return ctc_decode(path, characters), 0.0
    logp = np.log(probabilities + 1e-12)
    loss = logp[np.arange(len(path)), path] - logp[:, target]  # dilim dilim '@' yapmanın kaybı

    candidates: list[tuple[float, tuple[int, int]]] = []
    start = 0
    while start < len(path):
        end = start
        while end + 1 < len(path) and path[end + 1] == path[start]:
            end += 1
        if path[start] == BLANK:  # ekleme: boş dilimlerden en ucuz tek dilim
            step = start + int(loss[start : end + 1].argmin())
            candidates.append((float(loss[step]), (step, step)))
        else:  # değiştirme: karakterin bütün dilimleri
            candidates.append((float(loss[start : end + 1].sum()), (start, end)))
        start = end + 1

    for cost, (first, last) in sorted(candidates):
        if cost > max_cost:
            break
        forced = path.copy()
        forced[first : last + 1] = target
        text = ctc_decode(forced, characters)
        if acceptable(text):
            return text, cost
    return None
