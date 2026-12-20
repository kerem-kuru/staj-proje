"""Kısıtlı CTC kod çözme: e-posta satırında okunmamış '@' işaretinin modelin olasılıklarıyla bulunması."""
import numpy as np
import pytest
from PIL import Image

from readers.ocr.ctc import ctc_decode, force_character
from readers.ocr.recognizer import PaddleOcrRecognizer

CHARS = ["blank", "a", "b", "D", "O", "@", "k", "."]


def table(rows: list[dict[str, float]]) -> np.ndarray:
    """Her dilim için {karakter: olasılık}; kalan olasılık 'blank'e verilir."""
    probabilities = np.full((len(rows), len(CHARS)), 1e-4)
    for t, row in enumerate(rows):
        for char, p in row.items():
            probabilities[t, CHARS.index(char)] = p
        probabilities[t, 0] = max(1e-4, 1 - sum(row.values()))
    return probabilities


def test_ctc_decode_merges_repeats_and_drops_blanks():
    assert ctc_decode([1, 1, 0, 1, 2, 2, 0], CHARS) == "aab"


def test_letter_read_instead_of_at_is_replaced():
    """'aDb': 'D' dilimlerinde '@' ikinci sırada -> 'a@b'."""
    probabilities = table([{"a": 0.9}, {"D": 0.5, "@": 0.3}, {"D": 0.5, "@": 0.35}, {"b": 0.9}])
    text, cost = force_character(probabilities, CHARS, "@", max_cost=4.7)
    assert text == "a@b" and 0 < cost < 2


def test_missing_at_is_inserted_into_a_blank_step():
    probabilities = table([{"a": 0.9}, {"@": 0.2}, {"b": 0.9}])  # 2. dilimde 'boş' kazanıyor
    assert force_character(probabilities, CHARS, "@", max_cost=4.7)[0] == "a@b"


def test_at_is_not_forced_when_the_model_does_not_see_it():
    """Gerçekten '@' yazılmamışsa olasılığı her yerde çok düşüktür: zorlanmaz, biçim hatası raporlanır."""
    probabilities = table([{"a": 0.9}, {"k": 0.95}, {"b": 0.9}])
    assert force_character(probabilities, CHARS, "@", max_cost=4.7) is None


def test_existing_at_is_kept_as_is():
    probabilities = table([{"a": 0.9}, {"@": 0.8}, {"b": 0.9}])
    assert force_character(probabilities, CHARS, "@", max_cost=4.7) == ("a@b", 0.0)


class _FakePaddle(PaddleOcrRecognizer):
    """Modelsiz: satırların olasılık tabloları sabit; açgözlü okuma da bu tablolardan çıkar."""

    def __init__(self, tables):
        super().__init__()
        self._tables = tables

    def _characters(self):
        return CHARS

    def _probabilities(self, lines):
        return self._tables[: len(lines)]


LINE = Image.new("L", (10, 10), 255)
AT_HIDDEN = table([{"a": 0.9}, {"D": 0.5, "@": 0.35}, {"b": 0.9}])  # açgözlü okuma 'aDb'


def test_greedy_decode_matches_plain_recognition():
    assert [r.text for r in _FakePaddle([AT_HIDDEN]).recognize([LINE])] == ["aDb"]


def test_recognizer_forces_at_only_in_email_cells():
    results = _FakePaddle([AT_HIDDEN, AT_HIDDEN]).recognize_fields([LINE, LINE], ["company_email", None])
    assert [r.text for r in results] == ["a@b", "aDb"]  # e-posta olmayan satıra dokunulmaz


def test_one_at_per_cell_goes_to_the_cheapest_line():
    cheap = table([{"a": 0.9}, {"D": 0.5, "@": 0.45}, {"b": 0.9}])
    costly = table([{"a": 0.9}, {"D": 0.8, "@": 0.05}, {"b": 0.9}])
    results = _FakePaddle([costly, cheap]).recognize_fields([LINE, LINE], ["_contact", "_contact"])
    assert [r.text for r in results] == ["aDb", "a@b"]


def test_cell_that_already_has_at_is_untouched():
    has_at = table([{"k": 0.9}, {"@": 0.8}, {"b": 0.9}])
    results = _FakePaddle([has_at, AT_HIDDEN]).recognize_fields([LINE, LINE], ["supervisor_email"] * 2)
    assert [r.text for r in results] == ["k@b", "aDb"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("k@Omarmara.com.tr", "k@marmara.com.tr"), ("ali@ogrenci.edu.tr", "ali@ogrenci.edu.tr")],
)
def test_capital_o_after_at_is_the_at_sign_ring(raw, expected):
    """Büyük 'O' '@'ın dış çemberidir ve silinir; küçük 'o' gerçek alan adının parçasıdır."""
    from readers.ocr.postprocess import normalize_email

    assert normalize_email(raw) == expected


def test_unacceptable_placement_falls_back_to_next_candidate():
    """En ucuz yer satırın başıysa ('@aDb' e-posta olamaz) sıradaki aday denenir."""
    probabilities = table([{"a": 0.5, "@": 0.45}, {"D": 0.5, "@": 0.3}, {"b": 0.9}])
    text, _ = force_character(probabilities, CHARS, "@", 4.7, acceptable=lambda t: not t.startswith("@"))
    assert text == "a@b"


def test_capital_d_after_at_is_the_ring_too():
    from readers.ocr.postprocess import normalize_email

    assert normalize_email("ayse@Dogrenci.edu.tr") == "ayse@ogrenci.edu.tr"
    assert normalize_email("ali@dogus.edu.tr") == "ali@dogus.edu.tr"
