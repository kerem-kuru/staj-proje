import { Link } from 'react-router-dom'
import { readMethodLabel } from './readMethodLabels'
import { StatusBadge } from './StatusBadge'

// `selected` + `onToggle` verilirse satır seçimi (Ek-17 için) gösterilir.
export function DocumentTable({ documents, detailPath, showStudent = false, selected, onToggle }) {
  if (documents.length === 0) return <p className="muted">Belge bulunamadı.</p>
  const selectable = Boolean(selected && onToggle)
  const allSelected = selectable && documents.every((doc) => selected.has(doc.id))

  return (
    <table className="table">
      <thead>
        <tr>
          {selectable && (
            <th>
              <input
                type="checkbox"
                aria-label="Tümünü seç"
                checked={allSelected}
                onChange={() => documents.forEach((doc) => onToggle(doc.id, !allSelected))}
              />
            </th>
          )}
          <th>#</th>
          {showStudent && <th>Öğrenci</th>}
          {showStudent && <th>Bölüm</th>}
          <th>Dosya</th>
          <th>Statü</th>
          <th>Rev.</th>
          <th>Okuma</th>
          <th>Son rapor</th>
          <th>Güncellendi</th>
        </tr>
      </thead>
      <tbody>
        {documents.map((doc) => (
          <tr key={doc.id}>
            {selectable && (
              <td>
                <input
                  type="checkbox"
                  aria-label={`${doc.id} numaralı belgeyi seç`}
                  checked={selected.has(doc.id)}
                  onChange={(e) => onToggle(doc.id, e.target.checked)}
                />
              </td>
            )}
            <td>
              <Link to={detailPath(doc.id)}>{doc.id}</Link>
            </td>
            {showStudent && (
              <td>
                {doc.student_number} – {doc.student_name}
              </td>
            )}
            {showStudent && <td>{doc.student_department}</td>}
            <td>
              <Link to={detailPath(doc.id)}>{doc.original_filename}</Link>
            </td>
            <td>
              <StatusBadge status={doc.status} label={doc.status_display} />
            </td>
            <td>{doc.revision}</td>
            <td>{doc.read_method ? readMethodLabel(doc.read_method) : '—'}</td>
            <td>{doc.latest_report?.summary ?? (doc.is_processing ? 'İnceleniyor…' : '—')}</td>
            <td>{new Date(doc.updated_at).toLocaleString('tr-TR')}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
