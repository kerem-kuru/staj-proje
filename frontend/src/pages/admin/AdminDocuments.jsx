import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { documentsApi } from '../../api/documents'
import { getErrorMessage } from '../../api/errors'
import { DocumentFilters } from '../../components/DocumentFilters'
import { EMPTY_FILTERS, filterParams } from '../../components/filterParams'
import { DocumentTable } from '../../components/DocumentTable'
import { ErrorMessage } from '../../components/ErrorMessage'
import { usePolling } from '../../components/usePolling'

const COMPLETED = 'TAMAMLANDI'

// Tamamlanan belgeler ayrı sekmede listelenir; `completed` bu sekmeyi seçer ve Ek-17 üretimini açar.
export function AdminDocuments({ completed = false }) {
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [page, setPage] = useState(1)
  const [data, setData] = useState({ results: [], count: 0, next: null, previous: null })
  const [departments, setDepartments] = useState([])
  const [selected, setSelected] = useState(new Set())
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)

  const params = useCallback(() => {
    const base = filterParams(filters)
    return completed ? { ...base, status: COMPLETED } : { ...base, exclude_status: COMPLETED }
  }, [filters, completed])

  const load = useCallback(() => {
    documentsApi
      .list({ page, ...params() })
      .then(setData)
      .catch((err) => setError(getErrorMessage(err)))
  }, [page, params])

  useEffect(load, [load])
  usePolling(load, data.results.some((doc) => doc.is_processing))

  useEffect(() => {
    documentsApi
      .stats()
      .then((stats) => setDepartments(stats.departments))
      .catch(() => setDepartments([]))
  }, [])

  function changeFilters(next) {
    setFilters(next)
    setPage(1)
  }

  function toggle(id, checked) {
    setSelected((current) => {
      const next = new Set(current)
      if (checked) next.add(id)
      else next.delete(id)
      return next
    })
  }

  async function run(action) {
    setError('')
    setInfo('')
    setBusy(true)
    try {
      await action()
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function downloadEk17() {
    const sheets = await documentsApi.downloadEk17(ek17Params())
    if (sheets.length > 1) {
      const list = sheets.map(([department, count]) => `${department} (${count} öğrenci)`).join(', ')
      setInfo(`Ek-17 her bölüm için ayrı sayfa olarak oluşturuldu: ${list}. Excel'de alttaki sayfa sekmelerinden geçebilirsiniz.`)
    }
  }

  const ek17Params = () =>
    selected.size > 0 ? { ids: [...selected].join(',') } : filters.department ? { department: filters.department } : {}

  return (
    <>
      <h1>{completed ? 'Tamamlanan belgeler' : 'Başvurular'}</h1>
      <DocumentFilters
        filters={filters}
        onChange={changeFilters}
        departments={departments}
        showStatus={!completed}
      />
      <div className="toolbar">
        <span className="muted">{data.count} belge</span>
        <div className="actions">
          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={() => run(() => documentsApi.downloadReport(params()))}
            title="Listedeki başvuruların denetim sonuçları (Ek-17 değildir)"
          >
            Başvuru raporu indir (Excel)
          </button>
          {completed && (
            <button type="button" disabled={busy || data.count === 0} onClick={() => run(downloadEk17)}>
              {selected.size > 0 ? `Seçilen ${selected.size} belgeden Ek-17 oluştur` : 'Ek-17 oluştur (listedeki bölüm/tümü)'}
            </button>
          )}
        </div>
      </div>
      {!completed && (
        <p className="muted">
          Ek-17 (Staj Başvuru Listesi) yalnızca Tamamlandı statüsündeki belgelerden üretilir:{' '}
          <Link to="/yonetim/tamamlanan">Tamamlandı sekmesi</Link>.
        </p>
      )}
      {completed && data.count === 0 && (
        <p className="muted">
          Henüz tamamlanmış belge yok. Ek-17 için önce Onaylandı statüsündeki bir belgeyi detay sayfasından Tamamla.
        </p>
      )}
      <ErrorMessage message={error} />
      {info && (
        <p className="alert alert-info" role="status">
          {info}
        </p>
      )}
      <DocumentTable
        documents={data.results}
        detailPath={(id) => `/yonetim/belgeler/${id}`}
        showStudent
        selected={completed ? selected : undefined}
        onToggle={completed ? toggle : undefined}
      />
      <div className="actions">
        <button type="button" className="secondary" disabled={!data.previous} onClick={() => setPage(page - 1)}>
          ← Önceki
        </button>
        <button type="button" className="secondary" disabled={!data.next} onClick={() => setPage(page + 1)}>
          Sonraki →
        </button>
      </div>
    </>
  )
}
