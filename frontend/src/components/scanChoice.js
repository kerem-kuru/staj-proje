// Taranmış belge okuyucusu seçimi: reader boşsa sunucu varsayılanı (SCAN_READER) kullanılır.
export const EMPTY_SCAN_CHOICE = { reader: '', consent: false, external: false }

// Seçim dış servise (Gemini) gidiyorsa ve onay verilmediyse yüklemeyi durduran mesaj; yoksa boş.
export function scanChoiceError(choice) {
  return choice.external && !choice.consent
    ? 'Gemini ile okutmak için belgenizin Google’a gönderilmesine onay vermelisiniz.'
    : ''
}
