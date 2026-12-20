import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { documentsApi } from '../../api/documents'
import { getErrorMessage } from '../../api/errors'
import { ErrorMessage } from '../../components/ErrorMessage'
import { ExtractedDataTable } from '../../components/ExtractedDataTable'
import { GoogleFormCard } from '../../components/GoogleFormCard'
import { PlanSummary } from '../../components/PlanSummary'
import { ProcessingNotice } from '../../components/ReadMethod'
import { readMethodLabel } from '../../components/readMethodLabels'
import { ReportView } from '../../components/ReportView'
import { StatusBadge } from '../../components/StatusBadge'
import { usePolling } from '../../components/usePolling'

export function AdminDocumentDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [doc, setDoc] = useState(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(() => {
    documentsApi
      .get(id)
      .then((data) => {
        setDoc(data)
        setNote(data.admin_note)
      })
      .catch((err) => setError(getErrorMessage(err)))
  }, [id])

  useEffect(load, [load])
  usePolling(load, Boolean(doc?.is_processing))

  async function run(action) {
    setError('')
    try {
      const updated = await action()
      if (updated) {
        setDoc(updated)
        setNote(updated.admin_note)
      }
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  async function handleDelete() {
    if (!window.confirm('Belge kalıcı olarak silinsin mi?')) return
    await run(async () => {
      await documentsApi.remove(id)
      navigate('/yonetim')
    })
  }

  if (!doc) return error ? <ErrorMessage message={error} /> : <p className="muted">Yükleniyor…</p>

  return (
    <>
      <Link to="/yonetim">← Belgeler</Link>
      <h1>
        {doc.student_number} – {doc.student_name} <StatusBadge status={doc.status} label={doc.status_display} />
      </h1>
      <ErrorMessage message={error} />
      <ProcessingNotice doc={doc} />

      <section className="card">
        <h2>İşlemler</h2>
        <label className="stack">
          Yönetici notu / geri çevirme gerekçesi
          <textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        <div className="actions">
          {doc.permissions.can_complete && (
            <button type="button" onClick={() => run(() => documentsApi.complete(id))}>
              Tamamlandı olarak işaretle
            </button>
          )}
          {doc.permissions.can_reject && (
            <button type="button" className="warning" onClick={() => run(() => documentsApi.reject(id, note))}>
              Geri çevir (Hatalı/Eksik)
            </button>
          )}
          <button type="button" className="secondary" onClick={() => run(() => documentsApi.updateNote(id, note))}>
            Notu kaydet
          </button>
          <button type="button" className="secondary" onClick={() => run(() => documentsApi.download(id, doc.original_filename))}>
            Dosyayı indir
          </button>
          {doc.permissions.can_export_ek17 && (
            <button type="button" className="secondary" onClick={() => run(() => documentsApi.downloadEk17({ ids: String(doc.id) }))}>
              Ek-17 oluştur
            </button>
          )}
          <button type="button" className="danger" onClick={handleDelete}>
            Sil
          </button>
        </div>
      </section>

      <section className="card">
        <h2>Son denetim</h2>
        {doc.read_method && <p className="muted">Okuma yöntemi: {readMethodLabel(doc.read_method)}</p>}
        <ReportView report={doc.latest_report} />
      </section>

      <GoogleFormCard doc={doc} onChange={setDoc} admin />

      <section className="card">
        <h2>Öğrencinin seçtiği staj planı</h2>
        <PlanSummary doc={doc} />
      </section>

      <section className="card">
        <h2>Belgeden okunan bilgiler</h2>
        <ExtractedDataTable
          fields={doc.extracted_fields}
          ocrText={doc.extracted_data?.ocr_text}
          threshold={doc.confidence_threshold}
        />
      </section>

      <section className="card">
        <h2>Rapor geçmişi</h2>
        {doc.reports.map((report) => (
          <ReportView key={report.id} report={report} />
        ))}
      </section>
    </>
  )
}
