export function ProcessingNotice({ doc }) {
  if (!doc.is_processing) return null
  return (
    <p className="alert alert-info" role="status">
      Belge arka planda inceleniyor ({doc.status_display}). El yazısı/taranmış belgelerin okunması birkaç
      dakika sürebilir; sonuç hazır olunca bu sayfa kendiliğinden güncellenir.
    </p>
  )
}
