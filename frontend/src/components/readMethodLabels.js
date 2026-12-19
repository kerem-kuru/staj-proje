const LABELS = {
  pdf: 'PDF metin katmanı',
  docx: 'Word tablosu',
  gemini: 'Tarama / fotoğraf (Gemini)',
  trocr: 'OCR (TrOCR, el yazısı/tarama)',
  mock: 'Deneme okuyucu',
  auto: 'Otomatik',
}

export function readMethodLabel(method) {
  return LABELS[method] ?? method ?? '—'
}
