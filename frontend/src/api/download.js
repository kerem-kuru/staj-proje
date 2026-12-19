import { api } from './client'

// Yetki gerektiren dosya indirme: blob olarak alınır, geçici bağlantıyla kaydedilir. Yanıt başlıklarını döner.
export async function downloadFile(url, params, fallbackName) {
  const response = await api.get(url, { params, responseType: 'blob' })
  const disposition = response.headers['content-disposition'] ?? ''
  const match = /filename="?([^";]+)"?/.exec(disposition)
  const href = URL.createObjectURL(response.data)
  const link = Object.assign(document.createElement('a'), { href, download: match?.[1] ?? fallbackName })
  link.click()
  URL.revokeObjectURL(href)
  return response.headers
}

// Blob olarak dönen hata yanıtındaki JSON mesajını okunabilir hâle getirir.
export async function blobErrorToJson(error) {
  const data = error?.response?.data
  if (data instanceof Blob) {
    try {
      error.response.data = JSON.parse(await data.text())
    } catch {
      // JSON değilse olduğu gibi bırak
    }
  }
  return error
}
