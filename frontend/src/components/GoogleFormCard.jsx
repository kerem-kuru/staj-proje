import { useState } from 'react'
import { documentsApi } from '../api/documents'
import { getErrorMessage } from '../api/errors'
import { ErrorMessage } from './ErrorMessage'
import { Modal } from './Modal'

const STATUS_CLASS = { BEKLIYOR: 'badge-info', GONDERILDI: 'badge-success', HATA: 'badge-danger' }

// Staj evrakı teslim Google Form'u: adres girişi (geçersizse pop-up uyarı) ve gönderim durumu.
export function GoogleFormCard({ doc, onChange, admin = false }) {
  const form = doc.google_form
  const [url, setUrl] = useState(form?.form_url ?? '')
  const [saving, setSaving] = useState(false)
  const [popup, setPopup] = useState('')
  const [error, setError] = useState('')

  async function handleSave(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      onChange(await documentsApi.setGoogleForm(doc.id, url.trim()))
    } catch (err) {
      const fieldErrors = err?.response?.data?.errors?.form_url
      if (fieldErrors) setPopup(fieldErrors.join(' '))
      else setError(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  async function handleSubmit() {
    setError('')
    try {
      onChange(await documentsApi.submitGoogleForm(doc.id))
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  return (
    <section className="card">
      <h2>Staj evrakı teslim Google Formu</h2>
      {form ? (
        <p>
          <span className={`badge ${STATUS_CLASS[form.status] ?? 'badge-neutral'}`}>{form.status_display}</span>{' '}
          {form.form_title && <strong>{form.form_title}</strong>}
          <br />
          <span className="muted">{form.message}</span>
          {form.sent_at && (
            <span className="muted"> ({new Date(form.sent_at).toLocaleString('tr-TR')})</span>
          )}
        </p>
      ) : (
        <p className="muted">
          Form adresi girilmemiş. Belge "Tamamlandı" statüsüne geçtiğinde Ek-16'daki bilgiler bu forma otomatik
          olarak kaydedilir.
        </p>
      )}

      {form?.sent_answers && Object.keys(form.sent_answers).length > 0 && (
        <details>
          <summary>Forma gönderilen yanıtlar</summary>
          <table className="kv">
            <tbody>
              {Object.entries(form.sent_answers).map(([question, answer]) => (
                <tr key={question}>
                  <th>{question}</th>
                  <td>{answer}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}

      {doc.permissions.can_set_google_form && (
        <form className="upload-form" onSubmit={handleSave}>
          <input
            type="url"
            className="grow"
            placeholder="https://docs.google.com/forms/d/e/.../viewform"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            required
          />
          <button type="submit" disabled={saving}>
            {saving ? 'Form kontrol ediliyor…' : 'Form adresini kaydet'}
          </button>
        </form>
      )}
      {admin && doc.permissions.can_submit_google_form && (
        <button type="button" className="secondary" onClick={handleSubmit}>
          Forma şimdi gönder
        </button>
      )}
      <ErrorMessage message={error} />
      {popup && (
        <Modal title="Google Form adresi geçersiz" onClose={() => setPopup('')}>
          <p>{popup}</p>
        </Modal>
      )}
    </section>
  )
}
