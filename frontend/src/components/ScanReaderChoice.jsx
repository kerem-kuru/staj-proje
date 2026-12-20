import { useEffect, useState } from 'react'
import { documentsApi } from '../api/documents'

// Taranmış/fotoğraflanmış Ek-16'nın hangi yöntemle okunacağı. Gemini yalnızca sunucuda API anahtarı
// tanımlıysa listelenir. Metin katmanlı PDF ve Word tablosu her durumda doğrudan okunur.
export function ScanReaderChoice({ choice, onChange }) {
  const [options, setOptions] = useState([])

  useEffect(() => {
    documentsApi
      .scanReaders()
      .then(setOptions)
      .catch(() => setOptions([]))
  }, [])

  // Seçim yoksa (ya da önceki seçim artık sunulmuyorsa) varsayılan seçenek seçili gelir; dış servis
  // varsayılansa onay kutusu da görünür. Böylece hiçbir belge onaysız Gemini'ye gitmez.
  const current = options.find((option) => option.name === choice.reader)
  const fallbackOption = options.find((option) => option.default) ?? options[0]
  useEffect(() => {
    if (!current && fallbackOption) {
      onChange({ reader: fallbackOption.name, external: fallbackOption.external, consent: false })
    }
  }, [current, fallbackOption, onChange])

  if (options.length < 2) return null // tek seçenek varsa sorulacak bir şey yok

  function select(option) {
    onChange({ reader: option.name, external: option.external, consent: option.external ? choice.consent : false })
  }

  return (
    <fieldset className="plan-fields">
      <legend>El yazısı / taranmış belge nasıl okunsun?</legend>
      <div className="weekdays">
        {options.map((option) => (
          <label key={option.name}>
            <input
              type="radio"
              name="scan-reader"
              checked={choice.reader === option.name}
              onChange={() => select(option)}
            />{' '}
            {option.label}
          </label>
        ))}
      </div>
      <p className="muted">
        Bilgisayarda doldurulup PDF ya da Word olarak kaydedilmiş formlar bu seçimden bağımsız olarak doğrudan okunur.
      </p>
      {choice.external && (
        <div className="alert alert-warning">
          <p>
            <strong>Kişisel verilerin aktarımı (KVKK):</strong> Gemini seçilirse yüklediğiniz belge ve içindeki kişisel
            bilgileriniz (ad soyad, T.C. kimlik no, iletişim ve adres bilgileri, staj bilgileri) okunmak üzere yurt
            dışında bulunan Google sunucularına gönderilir. Onay vermezseniz belge bu sunucuda PaddleOCR ile okunur.
            Gemini o an yoğunsa ya da kota dolmuşsa belge yine PaddleOCR ile okunur ve raporda belirtilir.
          </p>
          <label>
            <input
              type="checkbox"
              checked={choice.consent}
              onChange={(e) => onChange({ ...choice, consent: e.target.checked })}
            />{' '}
            Belgemin Gemini ile okunması için Google’a gönderilmesine açık rıza veriyorum.
          </label>
        </div>
      )}
    </fieldset>
  )
}
