import { useState } from 'react'
import { EMPTY_STUDENT, HEALTH_OPTIONS } from './studentRecord'

export function StudentForm({ initial = EMPTY_STUDENT, submitLabel, onSubmit, onCancel }) {
  const [form, setForm] = useState(initial)
  const [errors, setErrors] = useState({})
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  const update = (field) => (event) => setForm((current) => ({ ...current, [field]: event.target.value }))

  async function handleSubmit(event) {
    event.preventDefault()
    setBusy(true)
    setErrors({})
    setMessage('')
    try {
      await onSubmit(form)
    } catch (err) {
      const data = err?.response?.data
      if (data?.errors && typeof data.errors === 'object') {
        setErrors(data.errors)
        setMessage('Kayıt yapılamadı; işaretli alanları düzeltin.')
      } else {
        setMessage(data?.detail || 'Kayıt yapılamadı. Lütfen tekrar deneyin.')
      }
    } finally {
      setBusy(false)
    }
  }

  function field(name, label, props = {}) {
    const problem = errors[name]
    return (
      <label>
        {label}
        <input value={form[name]} onChange={update(name)} aria-invalid={problem ? 'true' : undefined} {...props} />
        {problem && <span className="field-error">{[problem].flat().join(' ')}</span>}
      </label>
    )
  }

  return (
    <form className="stack" onSubmit={handleSubmit}>
      <div className="row">
        {field('student_number', 'Öğrenci numarası *', { required: true })}
        {field('first_name', 'Ad *', { required: true })}
        {field('last_name', 'Soyad *', { required: true })}
      </div>
      <div className="row">
        {field('national_id', 'T.C. / yabancı kimlik no', { inputMode: 'numeric', maxLength: 11 })}
        {field('nationality', 'Uyruk')}
        {field('birth_date', 'Doğum tarihi (GG.AA.YYYY)', { placeholder: '23.11.2003' })}
      </div>
      <div className="row">
        {field('department', 'Bölüm *', { required: true, placeholder: 'Yazılım Mühendisliği' })}
        {field('class_year', 'Sınıf', { inputMode: 'numeric' })}
        {field('submission_year', 'Teslim yılı', { placeholder: '2026-2027' })}
      </div>
      <div className="row">
        {field('previous_internship_days', 'Önceki staj gün sayısı', { inputMode: 'numeric' })}
        {field('email', 'E-posta', { type: 'email' })}
        {field('phone', 'Telefon', { placeholder: '+90 5xx xxx xx xx' })}
      </div>
      <label>
        Sağlık yardımı statüsü
        <select value={form.health_status} onChange={update('health_status')}>
          <option value="">— Seçilmedi (karşılaştırılmaz) —</option>
          {HEALTH_OPTIONS.map(([value, text]) => (
            <option key={value} value={value}>
              {value} - {text}
            </option>
          ))}
        </select>
        {errors.health_status && <span className="field-error">{[errors.health_status].flat().join(' ')}</span>}
      </label>
      <label>
        İkametgâh adresi
        <textarea
          rows={2}
          value={form.home_address}
          onChange={update('home_address')}
          placeholder="Umuttepe Mah., Yıldız Sok., No: 12, Daire: 3, İzmit/Kocaeli"
        />
        {errors.home_address && <span className="field-error">{[errors.home_address].flat().join(' ')}</span>}
      </label>
      {message && (
        <p className="alert alert-error" role="alert">
          {message}
        </p>
      )}
      <div className="actions">
        <button type="submit" disabled={busy}>
          {busy ? 'Kaydediliyor…' : submitLabel}
        </button>
        {onCancel && (
          <button type="button" className="secondary" onClick={onCancel} disabled={busy}>
            Vazgeç
          </button>
        )}
      </div>
    </form>
  )
}
