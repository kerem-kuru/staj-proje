import { useEffect, useState } from 'react'
import { documentsApi } from '../../api/documents'
import { getErrorMessage } from '../../api/errors'
import { DocumentFilters } from '../../components/DocumentFilters'
import { EMPTY_FILTERS, filterParams } from '../../components/filterParams'
import { ErrorMessage } from '../../components/ErrorMessage'
import { FormSubmissionList } from '../../components/FormSubmissionList'

// Tek serili yatay çubuk: değer metni tabloda yazılı, çubuk yalnızca büyüklüğü gösterir.
function CountTable({ title, rows, labelHeader, valueHeader = 'Adet' }) {
  const max = Math.max(1, ...rows.map((row) => row.value))
  return (
    <section className="card">
      <h2>{title}</h2>
      {rows.length === 0 ? (
        <p className="muted">Kayıt yok.</p>
      ) : (
        <table className="table stat-table">
          <thead>
            <tr>
              <th>{labelHeader}</th>
              <th className="num">{valueHeader}</th>
              <th aria-hidden="true" />
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} title={`${row.label}: ${row.value}`}>
                <td>{row.label}</td>
                <td className="num">{row.value}</td>
                <td className="bar-cell" aria-hidden="true">
                  <span className="bar" style={{ width: `${(row.value / max) * 100}%` }} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

function Tile({ label, value, hint }) {
  return (
    <div className="tile">
      <span className="muted">{label}</span>
      <strong>{value}</strong>
      {hint && <span className="muted small">{hint}</span>}
    </div>
  )
}

export function AdminReports() {
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [stats, setStats] = useState(null)
  const [forms, setForms] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    const params = filterParams(filters)
    Promise.all([documentsApi.stats(params), documentsApi.googleForms(params)])
      .then(([data, formRows]) => {
        setStats(data)
        setForms(formRows)
        setError('')
      })
      .catch((err) => setError(getErrorMessage(err)))
  }, [filters])

  async function downloadReport() {
    setError('')
    try {
      await documentsApi.downloadReport(filterParams(filters))
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  const count = (status) => stats?.by_status.find((s) => s.status === status)?.count ?? 0
  const confidence = stats?.ocr.average_confidence
  const sent = stats?.google_forms

  return (
    <>
      <h1>Raporlar</h1>
      <DocumentFilters filters={filters} onChange={setFilters} departments={stats?.departments ?? []} />
      <div className="toolbar">
        <span className="muted">Rakamlar seçili filtrelere göre ve her belgenin son denetimine göre hesaplanır.</span>
        <button type="button" className="secondary" onClick={downloadReport}>
          Excel raporu indir
        </button>
      </div>
      <ErrorMessage message={error} />
      {stats && (
        <>
          <div className="tiles">
            <Tile label="Toplam başvuru" value={stats.total} />
            <Tile label="Tamamlandı" value={count('TAMAMLANDI')} />
            <Tile label="Onay bekliyor" value={count('ONAYLANDI')} />
            <Tile label="Hatalı/Eksik" value={count('HATALI_EKSIK')} />
            <Tile
              label="Taramadan okunan"
              value={stats.ocr.documents}
              hint={confidence != null ? `ortalama güven %${Math.round(confidence * 100)}` : undefined}
            />
            <Tile
              label="Google Form'a gönderilen"
              value={sent.sent_documents}
              hint={`${sent.form_entered} formdan; toplam ${sent.deliveries} gönderim`}
            />
          </div>
          <div className="grid-2">
            <CountTable
              title="Statülere göre"
              labelHeader="Statü"
              rows={stats.by_status.map((s) => ({ key: s.status, label: s.label, value: s.count }))}
            />
            <CountTable
              title="Bölümlere göre"
              labelHeader="Bölüm"
              rows={stats.by_department.map((d) => ({ key: d.department, label: d.department, value: d.count }))}
            />
            <CountTable
              title="En sık hata türleri"
              labelHeader="Hata türü"
              valueHeader="Belge"
              rows={stats.top_issues.map((i) => ({ key: i.code, label: i.label, value: i.documents }))}
            />
            <CountTable
              title="En çok hata alan alanlar"
              labelHeader="Alan"
              rows={stats.top_fields.map((f) => ({ key: f.field, label: f.label, value: f.count }))}
            />
            <CountTable
              title="Okuma yöntemleri"
              labelHeader="Yöntem"
              rows={stats.by_read_method.map((m) => ({ key: m.method, label: m.label, value: m.count }))}
            />
            <CountTable
              title="Google Form gönderimleri"
              labelHeader="Durum"
              rows={stats.form_submissions.map((f) => ({ key: f.status, label: f.label, value: f.count }))}
            />
          </div>
          <FormSubmissionList rows={forms} />
          <p className="muted">
            Toplam {stats.totals.errors} hata ve {stats.totals.warnings} uyarı.
            {stats.ocr.fields > 0 &&
              ` Güven puanıyla okunan ${stats.ocr.fields} alandan ${stats.ocr.low_confidence_fields} tanesi düşük güvenle okundu.`}
          </p>
        </>
      )}
    </>
  )
}
