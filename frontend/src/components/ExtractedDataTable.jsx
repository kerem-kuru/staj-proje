// Alan etiketleri ve sırası backend'den gelir (readers/ek16.py).
function format(field) {
  if (field.unparsed) return `“${field.unparsed}” (anlaşılamadı)`
  const { value } = field
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? 'Evet' : 'Hayır'
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return new Date(value).toLocaleDateString('tr-TR')
  return String(value)
}

function ConfidenceCell({ value, threshold }) {
  if (value === null || value === undefined) return <td className="muted">—</td>
  const percent = Math.round(value * 100)
  return (
    <td className={value < threshold ? 'confidence-low' : 'confidence-ok'} title="OCR güven puanı">
      %{percent}
    </td>
  )
}

// OCR ile okunan belgede her alanın yanında güven puanı gösterilir; eşik okuma yöntemine göre backend'den gelir.
export function ExtractedDataTable({ fields, ocrText, threshold = 0.6 }) {
  if (!fields?.length) return <p className="muted">Belgeden okunan bilgi yok.</p>
  const isOcr = fields.some((field) => field.confidence !== null && field.confidence !== undefined)

  return (
    <>
      <table className="kv">
        {isOcr && (
          <thead>
            <tr>
              <th>Alan</th>
              <th>Okunan değer</th>
              <th>OCR güveni</th>
            </tr>
          </thead>
        )}
        <tbody>
          {fields.map((field) => (
            <tr key={field.name}>
              <th>{field.label}</th>
              <td>{format(field)}</td>
              {isOcr && <ConfidenceCell value={field.confidence} threshold={threshold} />}
            </tr>
          ))}
        </tbody>
      </table>
      {isOcr && ocrText && Object.keys(ocrText).length > 0 && (
        <details className="ocr-raw">
          <summary>OCR ham çıktısı (düzeltme öncesi)</summary>
          <table className="kv">
            <tbody>
              {Object.entries(ocrText).map(([cell, text]) => (
                <tr key={cell}>
                  <th>{cell}</th>
                  <td>
                    <code>{text}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </>
  )
}
