import { useCallback, useEffect, useState } from 'react'
import { getErrorMessage } from '../../api/errors'
import { studentsApi } from '../../api/students'
import { ErrorMessage } from '../../components/ErrorMessage'
import { FileUploadForm } from '../../components/FileUploadForm'
import { StudentForm } from '../../components/StudentForm'
import { EMPTY_STUDENT, studentToForm } from '../../components/studentRecord'

export function AdminStudents() {
  const [query, setQuery] = useState('')
  const [data, setData] = useState({ results: [], count: 0 })
  const [importResult, setImportResult] = useState(null)
  const [error, setError] = useState('')
  // Tek öğrenci formu: null = kapalı, {} = yeni öğrenci, öğrenci nesnesi = düzeltme
  const [editing, setEditing] = useState(null)
  const [saved, setSaved] = useState(null)

  const load = useCallback(() => {
    studentsApi
      .list(query ? { q: query } : {})
      .then(setData)
      .catch((err) => setError(getErrorMessage(err)))
  }, [query])

  useEffect(load, [load])

  async function handleImport(file) {
    const result = await studentsApi.importCsv(file)
    setImportResult(result)
    load()
  }

  async function handleSave(form) {
    const student = editing?.id ? await studentsApi.update(editing.id, form) : await studentsApi.create(form)
    setSaved({ student, created: !editing?.id })
    setEditing(null)
    load()
  }

  function startAdd() {
    setSaved(null)
    setEditing({})
  }

  function startEdit(student) {
    setSaved(null)
    setEditing(student)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  return (
    <>
      <h1>Öğrenci veri seti</h1>
      <section className="card">
        <div className="toolbar">
          <h2>{editing?.id ? `Öğrenciyi düzelt: ${editing.student_number}` : 'Tek öğrenci ekle'}</h2>
          {!editing && (
            <button type="button" onClick={startAdd}>
              + Öğrenci ekle
            </button>
          )}
        </div>
        <p className="muted">
          Veri setinde olmayan bir öğrenciyi (ör. dışarıdan getirilen bir Ek-16’nın sahibi) baştan veri seti
          yüklemeden ekler. Yüklenen Ek-16 bu kayıtla karşılaştırılır; boş bırakılan bilgi karşılaştırılmaz.
        </p>
        {saved && (
          <div className="alert alert-info">
            {saved.student.student_number} – {saved.student.full_name} {saved.created ? 'eklendi' : 'güncellendi'}.
            {!saved.student.has_account && (
              <> Öğrenci <strong>Kayıt ol</strong> ekranından bu numarayla hesap açıp Ek-16’yı yükleyebilir.</>
            )}
          </div>
        )}
        {editing && (
          <StudentForm
            key={editing.id ?? 'yeni'}
            initial={editing.id ? studentToForm(editing) : EMPTY_STUDENT}
            submitLabel={editing.id ? 'Kaydet' : 'Öğrenciyi ekle'}
            onSubmit={handleSave}
            onCancel={() => setEditing(null)}
          />
        )}
      </section>
      <section className="card">
        <h2>CSV içe aktar</h2>
        <p className="muted">
          Sütunlar:{' '}
          <code>
            ad;soyad;tc_kimlik_no;uyruk;ogrenci_no;dogum_tarihi;ikametgah_adresi;bolum;teslim_yili;onceki_staj_gun;eposta;telefon;saglik_statusu
          </code>{' '}
          (ayırıcı ; veya ,). Var olan öğrenci numaraları güncellenir.
        </p>
        <FileUploadForm accept=".csv" buttonLabel="İçe aktar" onUpload={handleImport} />
        {importResult && (
          <div className="alert alert-info">
            {importResult.created} öğrenci eklendi, {importResult.updated} güncellendi.
            {importResult.errors.length > 0 && (
              <ul>
                {importResult.errors.map((message) => (
                  <li key={message}>{message}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>

      <section className="card">
        <div className="toolbar">
          <input placeholder="Numara veya ad ara…" value={query} onChange={(e) => setQuery(e.target.value)} />
          <span className="muted">{data.count} öğrenci</span>
        </div>
        <ErrorMessage message={error} />
        <table className="table">
          <thead>
            <tr>
              <th>Numara</th>
              <th>Ad soyad</th>
              <th>Uyruk</th>
              <th>Bölüm</th>
              <th>Teslim yılı</th>
              <th>Önceki staj</th>
              <th>Telefon</th>
              <th>Hesap</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {data.results.map((s) => (
              <tr key={s.id}>
                <td>{s.student_number}</td>
                <td>{s.full_name}</td>
                <td>{s.nationality || '—'}</td>
                <td>{s.department}</td>
                <td>{s.submission_year || '—'}</td>
                <td>{s.previous_internship_days ?? '—'}</td>
                <td>{s.phone || '—'}</td>
                <td>{s.has_account ? 'Var' : 'Yok'}</td>
                <td>
                  <button type="button" className="secondary" onClick={() => startEdit(s)}>
                    Düzenle
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  )
}
