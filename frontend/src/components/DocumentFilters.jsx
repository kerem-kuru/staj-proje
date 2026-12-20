import { EMPTY_FILTERS } from './filterParams'

const STATUS_FILTERS = [
  { value: '', label: 'Tümü' },
  { value: 'ONAYLANDI', label: 'Onaylandı' },
  { value: 'HATALI_EKSIK', label: 'Hatalı/Eksik' },
  { value: 'INCELENIYOR', label: 'İnceleniyor' },
  { value: 'YUKLENDI', label: 'Yüklendi' },
]
const READ_METHODS = [
  { value: '', label: 'Tümü' },
  { value: 'pdf', label: 'PDF metin katmanı' },
  { value: 'docx', label: 'Word' },
  { value: 'paddleocr', label: 'Tarama / fotoğraf (PaddleOCR)' },
  { value: 'gemini', label: 'Tarama / fotoğraf (Gemini)' },
]
const FORM_STATUSES = [
  { value: '', label: 'Tümü' },
  { value: 'BEKLIYOR', label: 'Gönderilecek' },
  { value: 'GONDERILDI', label: 'Gönderildi' },
  { value: 'HATA', label: 'Gönderilemedi' },
  { value: 'YOK', label: 'Adres girilmemiş' },
]
const ORDERINGS = [
  { value: 'yeni', label: 'En yeni yükleme' },
  { value: 'eski', label: 'En eski yükleme' },
  { value: 'guncel', label: 'Son güncellenen' },
  { value: 'ogrenci', label: 'Öğrenci no' },
  { value: 'staj', label: 'Staj başlangıcı' },
]

function Select({ label, value, options, onChange }) {
  return (
    <label className="stack">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  )
}

// Yönetici listesi, raporlar ve Excel dökümü için ortak filtre çubuğu.
export function DocumentFilters({ filters, onChange, departments = [], showStatus = true }) {
  const set = (name) => (value) => onChange({ ...filters, [name]: value })
  const date = (name, label) => (
    <label className="stack">
      {label}
      <input type="date" value={filters[name]} onChange={(e) => set(name)(e.target.value)} />
    </label>
  )

  return (
    <div className="filters">
      <label className="stack grow">
        Ara (öğrenci no, ad, dosya)
        <input type="search" value={filters.q} onChange={(e) => set('q')(e.target.value)} placeholder="ör. 230201" />
      </label>
      {showStatus && <Select label="Statü" value={filters.status} options={STATUS_FILTERS} onChange={set('status')} />}
      <Select
        label="Bölüm"
        value={filters.department}
        options={[{ value: '', label: 'Tümü' }, ...departments.map((d) => ({ value: d, label: d }))]}
        onChange={set('department')}
      />
      <Select label="Okuma yöntemi" value={filters.read_method} options={READ_METHODS} onChange={set('read_method')} />
      <Select label="Google Form" value={filters.form_status} options={FORM_STATUSES} onChange={set('form_status')} />
      {date('uploaded_from', 'Yükleme (başlangıç)')}
      {date('uploaded_to', 'Yükleme (bitiş)')}
      {date('start_from', 'Staj başlangıcı ≥')}
      {date('start_to', 'Staj başlangıcı ≤')}
      <Select label="Sıralama" value={filters.ordering} options={ORDERINGS} onChange={set('ordering')} />
      <button type="button" className="secondary" onClick={() => onChange(EMPTY_FILTERS)}>
        Filtreleri temizle
      </button>
    </div>
  )
}
