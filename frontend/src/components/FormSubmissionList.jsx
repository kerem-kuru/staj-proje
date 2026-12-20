import { Link } from 'react-router-dom'

function formatTime(value) {
  return value ? new Date(value).toLocaleString('tr-TR') : '—'
}

// Bir gönderimde forma yazılan yanıtlar (soru başlığı -> değer)
function Answers({ answers }) {
  return (
    <table className="kv">
      <tbody>
        {Object.entries(answers).map(([question, answer]) => (
          <tr key={question}>
            <th>{question}</th>
            <td>{answer}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// Yönetici raporu: form adresi girilmiş başvurular, güncel durum ve forma gönderilmiş bütün yanıtlar.
export function FormSubmissionList({ rows }) {
  return (
    <section className="card">
      <h2>Google Form kayıtları</h2>
      {rows.length === 0 ? (
        <p className="muted">Seçili filtrelerde form adresi girilmiş başvuru yok.</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Öğrenci</th>
              <th>Form</th>
              <th>Durum</th>
              <th className="num">Gönderim</th>
              <th>Son gönderim</th>
              <th>Gönderilen yanıtlar</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.document_id}>
                <td>
                  <Link to={`/yonetim/belgeler/${row.document_id}`}>
                    {row.student_number} {row.student_name}
                  </Link>
                  <div className="muted small">{row.department}</div>
                </td>
                <td>
                  <a href={row.form_url} target="_blank" rel="noreferrer">
                    {row.form_title || 'Form'}
                  </a>
                </td>
                <td title={row.message}>{row.status_display}</td>
                <td className="num">{row.deliveries.length}</td>
                <td>{formatTime(row.deliveries[0]?.sent_at)}</td>
                <td>
                  {row.deliveries.length === 0 ? (
                    <span className="muted">—</span>
                  ) : (
                    row.deliveries.map((delivery, index) => (
                      <details key={delivery.sent_at + index}>
                        <summary>
                          {index === 0 ? 'Son gönderim' : 'Önceki gönderim'} ({formatTime(delivery.sent_at)},{' '}
                          {Object.keys(delivery.answers).length} soru)
                        </summary>
                        <Answers answers={delivery.answers} />
                      </details>
                    ))
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
